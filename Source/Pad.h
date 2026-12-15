#pragma once
#include <stdint.h>
#include <stddef.h>
// Face buttons named for position. All axes use positive right/up.
namespace bridge {
enum Key : uint32_t { South=1,East=2,West=4,North=8,L=16,R=32,ZL=64,ZR=128,
  Minus=256,Plus=512,LS=1024,RS=2048,Home=4096,Capture=8192,
  Up=16384,Right=32768,Down=65536,Left=131072 };
struct Pad {
  uint32_t keys=0;
  int16_t x=0,y=0,rx=0,ry=0;
  void put(Key k,bool on){if(on)keys|=k;}
  void hat(unsigned h){if(h>7)return; put(Up,h==7||h<=1);put(Right,h>=1&&h<=3);
    put(Down,h>=3&&h<=5);put(Left,h>=5);}
};
enum Source { Idle,Radio,Classic,Relay,Usb };
void startInputs();
Source readPad(Pad &p);
void enterPairing();
}
