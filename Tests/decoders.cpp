#include "../Source/main/Hid.h"
#include <cassert>
#include <cstdio>
using namespace bridge;
int main(){
  Pad s;
  uint8_t xb[16]={0,128,0,128,0,128,0,128,101,0,0,0,8,0x41,0x38,1};
  assert(xboxBle(s,xb,sizeof xb)&&s.keys==(Up|Left|South|L|Plus|Home|LS|Capture|ZL));
  assert(s.x==0&&s.y==-1);
  uint8_t ps[64]={1,128,128,128,128,0x22,0x12,1};
  assert(sony(s,ps,64,false)&&s.keys==(South|Right|R|Minus|Home));
  ps[5]=0;ps[6]=255;ps[8]=0x48;ps[9]=0x80;ps[10]=2;
  assert(sony(s,ps,64,true)&&s.keys==(East|ZR|RS|Capture));
  uint8_t gip[18]={32,0,1,14,0x14,0x1a,0xff,3,0,0,255,127};
  assert(xboxUsb(s,gip,18,true)&&s.keys==(South|Plus|Down|Right|L|ZL)&&s.x==32767);
  uint8_t guide[]={7,0x30,8,2,1,0};assert(xboxUsb(s,guide,6,true)&&(s.keys&Home));
  uint8_t x360[20]={0,20,0x61,0x21,0,255};
  assert(xboxUsb(s,x360,20,false)&&s.keys==(Up|Minus|LS|East|L|ZR));
  uint8_t desc[]={5,1,9,5,161,1,133,3,5,9,25,1,41,8,21,0,37,1,117,1,149,8,129,2,
    5,1,9,48,9,49,21,0,38,255,0,117,8,149,2,129,2,192};
  Hid hid{};assert(hid.parse(desc,sizeof desc));
  s={};uint8_t data[]={3,0x22,255,255};
  assert(hid.decode(s,data,4)&&s.keys==(East|R)&&s.x==32767&&s.y==-32767);
  assert(!hid.decode(s,data,3));assert(!hid.parse(desc,3));
  for(size_t n=0;n<11;n++){assert(!sony(s,ps,n,true));assert(!xboxBle(s,xb,n));assert(!xboxUsb(s,gip,n,true));}
  Framer f;int c=0,b;while((b=getchar())!=EOF)if(f.feed(b,s))++c;
  assert(c==1&&s.keys==(Up|Home|South)&&s.x==-32000&&s.y==4200&&s.rx==0&&s.ry==32767);
  puts("USB, BLE, HID and relay tests passed");
}
