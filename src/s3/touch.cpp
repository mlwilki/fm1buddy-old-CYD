// The board's touch panel (touch.h), over the one I2C bus each board has.
#include "touch.h"

#include <Arduino.h>
#ifndef CYD_ESP32
#include <Wire.h>
#endif
#include <driver/gpio.h>

#include "hal.h"

// the panel takes a moment to wake: its readings are empty until then
static uint32_t readyAt;

#ifdef SCREEN_ST77922

// --------------------------------------------------------------------------------- the 3.5" (its panel) ---
// The FNK0104N's touch controller is part of the panel (a Sitronix TDDI at 0x55): 16-bit registers, big-endian, and
// a touch report per finger (7 bytes: its flags, X, Y, ...) once the touch-info register says there are coordinates.
#define ADDR 0x55
#define REG_TOUCH_INFO 0x0010
#define REG_POINTS 0x0014
#define REG_MAX_TOUCHES 0x0009
#define REPORT 7
#define MAX_POINTS 10  // (which the panel has at most)

static uint8_t maxTouches = 2;
static bool asked;  // (the panel can still be starting when the app is: ask again until it answers)
static touch::Point last[2];
static int nLast;

static bool reg(uint16_t r, uint8_t* d, size_t n) {
  Wire.beginTransmission(ADDR);
  Wire.write(r >> 8);
  Wire.write(r & 0xFF);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom((uint8_t)ADDR, (uint8_t)n) != n) {
    return false;
  }
  for (size_t i = 0; i < n; i++) {
    d[i] = Wire.read();
  }
  return true;
}

void touch::begin() {
  gpio_hold_dis((gpio_num_t)TOUCH_RST);  // (held through a sleep: hal::sleep)
  gpio_hold_dis((gpio_num_t)TFT_BL);
  pinMode(TOUCH_INT, INPUT);
  pinMode(TOUCH_RST, OUTPUT);
  digitalWrite(TOUCH_RST, 0);
  delay(100);
  digitalWrite(TOUCH_RST, 1);
  readyAt = millis() + 300;
  Wire.begin(TOUCH_SDA, TOUCH_SCL, 400000);
}

int touch::read(Point* out, int max) {
  if ((int32_t)(millis() - readyAt) < 0) {
    return 0;  // (the panel is still waking)
  }
  if (!asked) {
    uint8_t n = 0;
    if (reg(REG_MAX_TOUCHES, &n, 1) && n && n <= MAX_POINTS) {
      maxTouches = n;
      asked = true;
      hal::log("touch: the panel's, %u points", (unsigned)n);
    }
  }
  uint8_t info;
  if (!reg(REG_TOUCH_INFO, &info, 1)) {
    return 0;
  }
  if (!(info & 0x08)) {
    // The controller only sets With Coord. when a new report is ready.  A
    // polling read between reports is not a release: returning zero here
    // makes LVGL see a press/release pair for every scan interval, which can
    // activate a button several times while one finger is held down.
    for (int i = 0; i < nLast; i++) {
      out[i] = last[i];
    }
    return nLast;
  }
  uint8_t r[REPORT * MAX_POINTS];
  const int n = max < maxTouches ? max : maxTouches;
  if (!reg(REG_POINTS, r, (size_t)maxTouches * REPORT)) {
    return 0;
  }
  nLast = 0;
  for (int i = 0; i < maxTouches && nLast < n; i++) {
    const uint8_t* p = r + i * REPORT;
    if (!(p[0] & 0x80)) {
      continue;  // (not a finger)
    }
    touch::Point& f = last[nLast++];
    f.x = (int16_t)((p[0] & 0x3F) << 8 | p[1]);
    f.y = (int16_t)(p[2] << 8 | p[3]);
    f.id = (uint8_t)i;
    f.weight = 32;  // (the panel leaves these out)
    f.area = 2;
  }
  for (int i = 0; i < nLast; i++) {
    out[i] = last[i];
  }
  return nLast;
}

void touch::sleep() {
  // (the touch controller is part of the panel: display::sleep's SLPIN has it too)
}

bool touch::regGet(uint8_t, uint8_t&) {
  return false;
}

bool touch::regSet(uint8_t, uint8_t) {
  return false;
}

#elif defined(SCREEN_NV3041A)

// ------------------------------------------------------------------------------- the JC4827W543C's GT911 ---
// The GT911: 16-bit registers, big-endian. Its status (0x814E: bit 7 a new report, the low 4 bits how many fingers),
// then 8 bytes a finger from 0x814F (track id, X, Y, size: little-endian), and the status cleared for the next one.
// It reports about every 10 ms: between two, the fingers are as they were. Its address is picked by INT's level as it
// leaves reset (low: 0x5D), but the other is tried too.
#define REG_STATUS 0x814E
#define REG_POINTS 0x814F
#define MAX_POINTS 5

static uint8_t addr = 0x5D;
static touch::Point last[2];
static int nLast;

static bool reg(uint16_t r, uint8_t* d, size_t n) {
  Wire.beginTransmission(addr);
  Wire.write(r >> 8);
  Wire.write(r & 0xFF);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(addr, (uint8_t)n) != n) {
    return false;
  }
  for (size_t i = 0; i < n; i++) {
    d[i] = Wire.read();
  }
  return true;
}

static bool regPut(uint16_t r, uint8_t v) {
  Wire.beginTransmission(addr);
  Wire.write(r >> 8);
  Wire.write(r & 0xFF);
  Wire.write(v);
  return !Wire.endTransmission();
}

void touch::begin() {
  gpio_hold_dis((gpio_num_t)TOUCH_RST);  // (in case a sleep held them)
  gpio_hold_dis((gpio_num_t)TFT_BL);
  pinMode(TOUCH_INT, OUTPUT);  // INT low out of reset: address 0x5D
  digitalWrite(TOUCH_INT, 0);
  pinMode(TOUCH_RST, OUTPUT);
  digitalWrite(TOUCH_RST, 0);
  delay(10);
  digitalWrite(TOUCH_RST, 1);
  delay(10);
  pinMode(TOUCH_INT, INPUT);
  readyAt = millis() + 100;
  Wire.begin(TOUCH_SDA, TOUCH_SCL, 400000);
}

int touch::read(Point* out, int max) {
  if ((int32_t)(millis() - readyAt) < 0) {
    return 0;  // (the panel is still waking)
  }
  uint8_t st;
  if (!reg(REG_STATUS, &st, 1)) {
    static bool other;  // (no answer: the other address, once)
    if (!other) {
      other = true;
      addr = addr == 0x5D ? 0x14 : 0x5D;
      hal::log("touch: GT911 at 0x%02X", addr);
    }
    return 0;
  }
  if (st & 0x80) {  // a new report
    const int n = st & 0x0F;
    uint8_t r[8 * MAX_POINTS];
    nLast = 0;
    if (n && n <= MAX_POINTS && reg(REG_POINTS, r, (size_t)n * 8)) {
      for (int i = 0; i < n && nLast < 2; i++) {
        const uint8_t* p = r + i * 8;
        Point& f = last[nLast++];
        f.id = p[0];
        f.x = (int16_t)(p[1] | p[2] << 8);
        f.y = (int16_t)(p[3] | p[4] << 8);
        const int size = p[5] | p[6] << 8;
        f.weight = (uint8_t)(size > 255 ? 255 : size);
        f.area = 2;
      }
    }
    regPut(REG_STATUS, 0);
  }
  const int got = nLast < max ? nLast : max;
  for (int i = 0; i < got; i++) {
    out[i] = last[i];
  }
  return got;
}

void touch::sleep() {
  // (hal::sleep doesn't sleep on this board yet)
}

bool touch::regGet(uint8_t, uint8_t&) {
  return false;
}

bool touch::regSet(uint8_t, uint8_t) {
  return false;
}

#elif defined(CYD_ESP32)

// ------------------------------------------------------------------------------- Classic CYD XPT2046 (bit-banged) ---
// GPIO bit-banged SPI keeps both hardware SPI hosts (SPI2 TFT and SPI3 SD) free of contention.
#include <hal/gpio_ll.h>

static uint16_t xptXfer(uint8_t cmd) {
  uint16_t v = 0;
  for (int i = 7; i >= 0; i--) {
    digitalWrite(XPT_MOSI, (cmd >> i) & 1);
    digitalWrite(XPT_CLK, 1);
    esp_rom_delay_us(1);
    digitalWrite(XPT_CLK, 0);
    esp_rom_delay_us(1);
  }
  digitalWrite(XPT_MOSI, 0);
  for (int i = 0; i < 16; i++) {
    digitalWrite(XPT_CLK, 1);
    esp_rom_delay_us(1);
    v = (uint16_t)((v << 1) | (digitalRead(XPT_MISO) ? 1 : 0));
    digitalWrite(XPT_CLK, 0);
    esp_rom_delay_us(1);
  }
  return (v >> 3) & 0x0FFF;
}

static int med3(int a, int b, int c) {
  if (a > b) std::swap(a, b);
  if (b > c) std::swap(b, c);
  if (a > b) std::swap(a, b);
  return b;
}

void touch::begin() {
  gpio_hold_dis((gpio_num_t)TFT_BL);
  pinMode(XPT_CS, OUTPUT);
  digitalWrite(XPT_CS, 1);
  pinMode(XPT_CLK, OUTPUT);
  digitalWrite(XPT_CLK, 0);
  pinMode(XPT_MOSI, OUTPUT);
  digitalWrite(XPT_MOSI, 0);
  pinMode(XPT_MISO, INPUT);
  pinMode(XPT_IRQ, INPUT);
  readyAt = millis() + 50;
}

int touch::read(Point* out, int max) {
  if (max < 1 || (int32_t)(millis() - readyAt) < 0 || digitalRead(XPT_IRQ)) {
    return 0;
  }
  digitalWrite(XPT_CS, 0);
  int z1 = xptXfer(0xB1);
  int z2 = xptXfer(0xC1);
  int z = z1 + 4095 - z2;
  if (z < 350) {
    xptXfer(0x90);  // power down ADC, re-enable PENIRQ
    digitalWrite(XPT_CS, 1);
    return 0;
  }
  int xs[3], ys[3];
  for (int i = 0; i < 3; i++) {
    xs[i] = xptXfer(0xD1);
    ys[i] = xptXfer(i == 2 ? 0x90 : 0x91);
  }
  digitalWrite(XPT_CS, 1);
  if (digitalRead(XPT_IRQ)) {
    return 0;  // released during read
  }
  int rx = med3(xs[0], xs[1], xs[2]);
  int ry = med3(ys[0], ys[1], ys[2]);
  // Portrait pixels (240x320) matching display::toScreen(): x = py, y = 239 - px
  out[0].x = (int16_t)constrain(239 - (rx - 300) * 239 / 3500, 0, 239);
  out[0].y = (int16_t)constrain(((4095 - ry) - 300) * 319 / 3500, 0, 319);
  out[0].id = 0;
  out[0].weight = (uint8_t)constrain((z - 300) / 10, 16, 255);
  out[0].area = 2;
  return 1;
}

void touch::sleep() {
  // XPT_IRQ wakes ESP32 via EXT0 while PENIRQ stays armed
}

bool touch::regGet(uint8_t, uint8_t&) {
  return false;
}

bool touch::regSet(uint8_t, uint8_t) {
  return false;
}

#else

// -------------------------------------------------------------------------------------- the 2.8" and 4" ---
// The FT6336: its TD_STATUS, then per finger XH (its event in the top 2 bits) XL YH (its id in the top 4) YL, WEIGHT,
// MISC (area in the top 4)
#define ADDR 0x38

void touch::begin() {
  gpio_hold_dis((gpio_num_t)TOUCH_RST);  // (held through a sleep: hal::sleep)
  gpio_hold_dis((gpio_num_t)TFT_BL);
  pinMode(TOUCH_INT, INPUT);
  pinMode(TOUCH_RST, OUTPUT);
  digitalWrite(TOUCH_RST, 0);
  delay(10);
  digitalWrite(TOUCH_RST, 1);
  readyAt = millis() + 300;
  Wire.begin(TOUCH_SDA, TOUCH_SCL, 400000);
}

int touch::read(Point* out, int max) {
  if ((int32_t)(millis() - readyAt) < 0) {
    return 0;  // (the panel is still waking)
  }
  uint8_t r[13];
  Wire.beginTransmission(ADDR);
  Wire.write(0x02);
  if (Wire.endTransmission(false) || Wire.requestFrom(ADDR, 13) != 13) {
    return 0;
  }
  for (uint8_t& b : r) {
    b = Wire.read();
  }
  const uint8_t n = r[0] & 0x0F;
  int got = 0;
  for (int i = 0; i < n && i < 2 && got < max; i++) {
    const uint8_t* p = r + 1 + i * 6;
    if (p[0] >> 6 == 1) {
      continue;  // lifted
    }
    Point& f = out[got++];
    f.x = (int16_t)((p[0] & 0x0F) << 8 | p[1]);  // the panel's portrait pixels
    f.y = (int16_t)((p[2] & 0x0F) << 8 | p[3]);
    f.id = p[2] >> 4;
    f.weight = p[4];
    f.area = p[5] >> 4;
  }
  return got;
}

bool touch::regGet(uint8_t r, uint8_t& v) {
  Wire.beginTransmission(ADDR);
  Wire.write(r);
  if (Wire.endTransmission(false) || Wire.requestFrom(ADDR, 1) != 1) {
    return false;
  }
  v = Wire.read();
  return true;
}

bool touch::regSet(uint8_t r, uint8_t v) {
  Wire.beginTransmission(ADDR);
  Wire.write(r);
  Wire.write(v);
  return !Wire.endTransmission();
}

void touch::sleep() {
  // its G_MODE (0xA4) to 0: polling, so its interrupt is still there to wake the chip, and no gesture wakes it first
  Wire.beginTransmission(ADDR);
  Wire.write(0xA4);
  Wire.write(0);
  Wire.endTransmission();
}

#endif
