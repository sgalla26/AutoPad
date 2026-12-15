// Switch 2 controller adapter | ESP32-S3
#include <Arduino.h>
#include "Controller.h"
#include "Pad.h"

constexpr bool matchXboxLetters = false;  // default: same physical positions
constexpr bool invertY = false;
constexpr int deadZone = 2400;             // 0..32000
constexpr unsigned selectMs = 950;

static bool ready=false;
static float axis(int a) {
  if (a >= -deadZone && a <= deadZone) return 0;
  return constrain((a+(a<0?deadZone:-deadZone))/float(32767-deadZone),-1.f,1.f);
}
void setup() {
  pinMode(0,INPUT_PULLUP);
  ready=startController();
  if(ready) bridge::startInputs();
  else printf("Switch 2 initialization failed\n");
}
void loop() {
  using namespace bridge;
  if(!ready){delay(500);return;}
  static unsigned started=0,held=0;
  static bool streamed=false,wasDown=false,requested=false;
  static Source last=Idle;
  unsigned now=millis();
  bool down=digitalRead(0)==LOW;
  if(down&&!wasDown){held=now;requested=false;}
  if(down&&!requested&&now-held>=2000){enterPairing();requested=true;}
  if(!down&&wasDown&&!requested&&!controllerConnected())wakeController();
  wasDown=down;
  Pad p;
  auto src=readPad(p);
  bool streaming=controllerStreaming();
  if(streaming&&(!streamed||(src!=Idle&&src!=last)))started=now;
  if(last!=src||streamed!=streaming){
    const char *names[]={"waiting","Xbox BLE","Classic receiver","Fedora relay","USB"};
    printf("Source=%s Switch streaming=%d\n",names[src],streaming);
  }
  bool select=streaming&&now-started<selectMs;
  last=src;streamed=streaming;
  espp::switch2::Pro2InputReport r;
  r.set_power(9,false,false);
  auto k=p.keys;
  r.set_a(k&(matchXboxLetters?South:East));r.set_b(k&(matchXboxLetters?East:South));
  r.set_x(k&(matchXboxLetters?West:North));r.set_y(k&(matchXboxLetters?North:West));
  r.set_up(k&Up);r.set_down(k&Down);r.set_left(k&Left);r.set_right(k&Right);
  r.set_l(select||(k&L));r.set_r(select||(k&R));r.set_zl(k&ZL);r.set_zr(k&ZR);
  r.set_minus(k&Minus);r.set_plus(k&Plus);r.set_home(k&Home);r.set_capture(k&Capture);
  r.set_lstick(k&LS);r.set_rstick(k&RS);
  r.set_left_stick(axis(p.x),axis(invertY?-p.y:p.y));
  r.set_right_stick(axis(p.rx),axis(invertY?-p.ry:p.ry));
  sendControllerInput(r);
  delay(4);
}
