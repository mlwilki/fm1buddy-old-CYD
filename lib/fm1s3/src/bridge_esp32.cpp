// Classic ESP32 (no native USB OTG) stubs and framed Serial USB-MIDI Host Bridge (for tools/cyd_bridge.py).
#include <sdkconfig.h>
#if !CONFIG_IDF_TARGET_ESP32S3

#include <Arduino.h>
#include <string.h>

#include "board.h"
#include "hal.h"
#include "midi.h"
#include "port.h"

// Frame format: [0xF1][0x4D][cmd:1][len_lo:1][len_hi:1][payload:len][xor_crc:1]
// xor_crc is XOR of cmd, len_lo, len_hi, and all payload bytes.
#define BR_SYNC0 0xF1
#define BR_SYNC1 0x4D
#define BR_MAX_PAYLOAD 256

enum {
  CMD_HELLO = 0x01,
  CMD_BYE = 0x02,
  CMD_PING = 0x03,
  CMD_MOUNT = 0x10,
  CMD_UMOUNT = 0x11,
  CMD_MIDI_IN = 0x20,
  CMD_HELLO_ACK = 0x81,
  CMD_PONG = 0x83,
  CMD_MIDI_OUT = 0xA0,
};

static bool active;
static uint32_t activeBaud = 115200;
static uint32_t lastSeenMs;
static uint32_t ledOffAt;
static uint32_t sent[MIDI_USB];

static void blink() {
  if (!ledOffAt) {
    port::led(0, 16, 16);
  }
  ledOffAt = millis() + 20;
}

static void sendFrame(uint8_t cmd, const uint8_t* payload, uint16_t len) {
  uint8_t hdr[5] = {BR_SYNC0, BR_SYNC1, cmd, (uint8_t)(len & 0xFF), (uint8_t)(len >> 8)};
  uint8_t crc = cmd ^ hdr[3] ^ hdr[4];
  for (uint16_t i = 0; i < len; i++) {
    crc ^= payload[i];
  }
  Serial.write(hdr, sizeof hdr);
  if (len) {
    Serial.write(payload, len);
  }
  Serial.write(&crc, 1);
}

static void unmountAll() {
  for (int d = 0; d < MIDI_USB; d++) {
    midi::umount(d);
    sent[d] = 0;
  }
}

static void endBridge() {
  if (!active) {
    return;
  }
  unmountAll();
  active = false;
  if (activeBaud != 115200) {
    Serial.flush();
    Serial.updateBaudRate(115200);
    activeBaud = 115200;
  }
  hal::log("bridge: disconnected");
}

static void handleFrame(uint8_t cmd, const uint8_t* p, uint16_t len) {
  lastSeenMs = millis();
  switch (cmd) {
    case CMD_HELLO: {
      uint32_t reqBaud = 0;
      if (len >= 4) {
        reqBaud = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
      }
      if (!active) {
        unmountAll();
      }
      active = true;
      uint8_t ack[4] = {'F', 'M', '1', 'B'};
      sendFrame(CMD_HELLO_ACK, ack, sizeof ack);
      Serial.flush();
      if (reqBaud >= 115200 && reqBaud <= 921600 && reqBaud != activeBaud) {
        Serial.updateBaudRate(reqBaud);
        activeBaud = reqBaud;
      }
      hal::log("bridge: connected (%u baud)", (unsigned)activeBaud);
      break;
    }
    case CMD_BYE:
      endBridge();
      break;
    case CMD_PING:
      if (active) {
        sendFrame(CMD_PONG, nullptr, 0);
      }
      break;
    case CMD_MOUNT: {
      if (len < 13) {
        break;
      }
      uint8_t slot = p[0];
      if (slot >= MIDI_USB) {
        break;
      }
      uint16_t vid = (uint16_t)p[1] | ((uint16_t)p[2] << 8);
      uint16_t pid = (uint16_t)p[3] | ((uint16_t)p[4] << 8);
      char portStr[9];
      memcpy(portStr, p + 5, 8);
      portStr[8] = 0;
      char name[33];
      size_t nlen = len - 13;
      if (nlen > 32) nlen = 32;
      memcpy(name, p + 13, nlen);
      name[nlen] = 0;
      sent[slot] = 0;
      midi::mount(slot, vid, pid, name, portStr);
      break;
    }
    case CMD_UMOUNT:
      if (len >= 1 && p[0] < MIDI_USB) {
        sent[p[0]] = 0;
        midi::umount(p[0]);
      }
      break;
    case CMD_MIDI_IN: {
      if (len < 5) {
        break;
      }
      uint8_t slot = p[0];
      if (slot >= MIDI_USB) {
        break;
      }
      for (uint16_t off = 1; off + 4 <= len; off += 4) {
        if (p[off] & 0x0F) {
          midi::in(slot, p + off);
        }
      }
      blink();
      break;
    }
  }
}

bool board::bridgeActive() {
  return active;
}

void board::bridgeLoop() {
  if (active) {
    midi::service(0, MIDI_USB);
    if (millis() - lastSeenMs > 5000) {
      endBridge();
    }
  }
  if (ledOffAt && (int32_t)(millis() - ledOffAt) >= 0) {
    port::led(0, 0, 0);
    ledOffAt = 0;
  }
}

void board::serialPoll(void (*onLine)(const char* line)) {
  enum { TEXT, SYNC1, CMD, LEN_LO, LEN_HI, PAYLOAD, CRC };
  static uint8_t st = TEXT;
  static uint8_t cmd, crc;
  static uint16_t len, pos;
  static uint8_t buf[BR_MAX_PAYLOAD];
  static char line[160];
  static uint8_t ln;

  while (Serial.available() > 0) {
    uint8_t b = (uint8_t)Serial.read();
    switch (st) {
      case TEXT:
        if (b == BR_SYNC0) {
          st = SYNC1;
          break;
        }
        if (!active && onLine) {
          if (b != '\n' && b != '\r') {
            if (ln < sizeof line - 1) {
              line[ln++] = (char)b;
            }
          } else {
            line[ln] = 0;
            ln = 0;
            onLine(line);
          }
        }
        break;
      case SYNC1:
        if (b == BR_SYNC1) {
          st = CMD;
        } else {
          st = TEXT;
          if (!active && onLine && b != '\n' && b != '\r' && ln < sizeof line - 1) {
            line[ln++] = (char)b;
          }
        }
        break;
      case CMD:
        cmd = b;
        crc = b;
        st = LEN_LO;
        break;
      case LEN_LO:
        len = b;
        crc ^= b;
        st = LEN_HI;
        break;
      case LEN_HI:
        len |= (uint16_t)b << 8;
        crc ^= b;
        if (len > BR_MAX_PAYLOAD) {
          st = TEXT;
        } else if (len == 0) {
          st = CRC;
        } else {
          pos = 0;
          st = PAYLOAD;
        }
        break;
      case PAYLOAD:
        buf[pos++] = b;
        crc ^= b;
        if (pos >= len) {
          st = CRC;
        }
        break;
      case CRC:
        st = TEXT;
        if (b == crc) {
          handleFrame(cmd, buf, len);
        }
        break;
    }
  }
}

uint32_t hal::midiOut(int d, const uint8_t* packets, uint32_t n) {
  if (d >= MIDI_USB) {
    return board::bleOut(d, packets, n);
  }
  if (!active || d < 0 || !n) {
    return n;
  }
  uint32_t k = n > 16 ? 16 : n;
  uint8_t out[1 + 64];
  out[0] = (uint8_t)d;
  memcpy(out + 1, packets, k * 4);
  sendFrame(CMD_MIDI_OUT, out, (uint16_t)(1 + k * 4));
  sent[d] += k * 4;
  blink();
  return k;
}

uint32_t hal::midiSent(int d) {
  return (d >= 0 && d < MIDI_USB) ? sent[d] : 0;
}

bool hal::usbHost() { return active; }
bool hal::storageThere(uint16_t, uint16_t) { return false; }
bool hal::storageSeen(uint16_t, uint16_t) { return false; }
bool hal::storageCommand(const uint8_t*, uint8_t, bool, uint8_t*, uint32_t, uint32_t*, uint32_t) { return false; }
void hal::usbRestart() {}

bool hal::audioIn(AudioIn&) { return false; }
void hal::audioOn(bool) {}
uint32_t hal::audioRead(uint8_t*, uint32_t) { return 0; }
uint32_t hal::audioLost() { return 0; }
void board::audioPoll() {}

void hal::keyStart() {}
int hal::keyState() { return KEY_IDLE; }

int hal::diskState() { return DISK_WAITING; }
void board::diskBegin() {}

void board::computerBegin() {}
bool board::computerOn() { return false; }
uint32_t board::computerOut(const uint8_t*, uint32_t n) { return n; }

int board::usbSlot(uint8_t) { return -1; }
void board::usbHostBegin() {}

#endif
