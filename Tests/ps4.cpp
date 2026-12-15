#include "../Optional_ESP32/Source/main/Sony.h"
#include <cassert>
#include <cstdio>
using namespace bridge;
int main(){
  uint8_t raw[]={128,128,128,128,0x28,0,1,0,0};
  Pad p;
  assert(decodeSonyBT(p,1,raw,9)&&p.keys==(South|Home));
  uint8_t ext[]={0,0,128,128,128,128,0x18,0x41,2,0,255};
  assert(decodeSonyBT(p,0x11,ext,sizeof ext)&&p.keys==(West|LS|L|Capture|ZR));
  assert(!decodeSonyBT(p,0x11,ext,9));
  uint8_t wire[15];makeFrame(wire,p);
  Framer fr;Pad got;int frames=0;
  for(auto b:wire)if(fr.feed(b,got))frames++;
  assert(frames==1&&got.keys==p.keys&&got.x==0&&got.y==0);
  puts("DualShock short, extended and UART framing passed");
}
