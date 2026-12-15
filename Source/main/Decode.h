#pragma once
#include "../Pad.h"
namespace bridge {
inline uint16_t wordAt(const uint8_t *p){return p[0]|(uint16_t(p[1])<<8);}
inline int16_t stick8(int n){return (n-128)*255;}
inline bool xboxBle(Pad &s,const uint8_t *p,size_t n){
  if(n!=16 && n!=15)return false;
  s={}; s.x=int(wordAt(p))-32768;s.y=32767-int(wordAt(p+2));
  s.rx=int(wordAt(p+4))-32768;s.ry=32767-int(wordAt(p+6));
  s.put(ZL,wordAt(p+8)>100);s.put(ZR,wordAt(p+10)>100);
  s.hat(unsigned(p[12]&15)-1);auto a=p[13],b=p[14];
  s.put(South,a&1);s.put(East,a&2);s.put(West,a&8);s.put(North,a&16);
  s.put(L,a&64);s.put(R,a&128);s.put(Minus,b&4);s.put(Plus,b&8);
  s.put(Home,b&16);s.put(LS,b&32);s.put(RS,b&64);s.put(Capture,n==16&&(p[15]&1));return true;
}
inline bool sony(Pad &s,const uint8_t *p,size_t n,bool ps5){
  if(n<11||p[0]!=1)return false;
  s={};s.x=stick8(p[1]);s.y=-stick8(p[2]);s.rx=stick8(p[3]);s.ry=-stick8(p[4]);
  int i=ps5?8:5;auto a=p[i],b=p[i+1],c=p[i+2];s.hat(a&15);
  s.put(West,a&16);s.put(South,a&32);s.put(East,a&64);s.put(North,a&128);
  s.put(L,b&1);s.put(R,b&2);s.put(ZL,(b&4)||p[ps5?5:8]>24);s.put(ZR,(b&8)||p[ps5?6:9]>24);
  s.put(Minus,b&16);s.put(Plus,b&32);s.put(LS,b&64);s.put(RS,b&128);
  s.put(Home,c&1);s.put(Capture,c&2);return true;
}
inline bool xboxUsb(Pad &s,const uint8_t *p,size_t n,bool gip){
  if(gip && n>=6 && p[0]==7){s.keys&=~Home;s.put(Home,p[4]&1);return true;}
  if(gip?(n<18||p[0]!=32):(n<14||p[0]!=0||p[1]!=20))return false;
  uint32_t home=gip?s.keys&Home:0;s={};s.keys=home;
  uint8_t a=p[gip?4:3],b=p[gip?5:2];s.keys|=a>>4;
  s.put(Up,b&1);s.put(Down,b&2);s.put(Left,b&4);s.put(Right,b&8);
  if(gip){
    s.put(Plus,a&4);s.put(Minus,a&8);s.put(L,b&16);s.put(R,b&32);
    s.put(LS,b&64);s.put(RS,b&128);s.put(ZL,wordAt(p+6)>100);s.put(ZR,wordAt(p+8)>100);
    s.put(Capture,n>=32&&(p[n-18]&1));
  }else{
    s.put(Plus,b&16);s.put(Minus,b&32);s.put(LS,b&64);s.put(RS,b&128);
    s.put(L,a&1);s.put(R,a&2);s.put(Home,a&4);s.put(ZL,p[4]>24);s.put(ZR,p[5]>24);
  }
  auto q=p+(gip?10:6);s.x=wordAt(q);s.y=wordAt(q+2);s.rx=wordAt(q+4);s.ry=wordAt(q+6);
  return true;
}
// Fedora relay: 2 sync bytes, little-endian keys+axes, CRC8 over 12 bytes.
struct Framer {
  uint8_t buf[15]{}; unsigned len=0;
  bool feed(uint8_t b,Pad &s) {
    if(!len&&b!=0xa5)return false;
    if(len==1&&b!=0x5a){len=b==0xa5;return false;}
    buf[len++]=b;if(len!=15)return false;
    len=0;uint8_t crc=0;
    for(int i=2;i<14;++i){crc^=buf[i];for(int j=0;j<8;++j)crc=(crc<<1)^((crc&128)?7:0);}
    if(crc!=b)return false;
    s.keys=wordAt(buf+2)|(uint32_t(wordAt(buf+4))<<16);
    s.x=wordAt(buf+6);s.y=wordAt(buf+8);s.rx=wordAt(buf+10);s.ry=wordAt(buf+12);
    return true;
  }
};
}
