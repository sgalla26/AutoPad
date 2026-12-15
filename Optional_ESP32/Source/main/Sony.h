#pragma once
#include "Decode.h"
#include <cstring>
namespace bridge {
// ESP-IDF removes the leading Bluetooth report ID.
inline bool decodeSonyBT(Pad& s,uint8_t id,const uint8_t *data,size_t size){
  bool dualSense=id==0x31;
  if(id!=1 && id!=0x11 && !dualSense)return false;
  unsigned skip=id==0x11?2:dualSense?1:0;
  if(size<skip+(dualSense?10:9))return false;
  uint8_t report[11]={1};
  memcpy(report+1,data+skip,dualSense?10:9);
  return sony(s,report,sizeof report,dualSense);
}
inline void makeFrame(uint8_t (&buf)[15],const Pad &p){
  buf[0]=0xa5;buf[1]=0x5a;
  memcpy(buf+2,&p.keys,4);
  const int16_t axes[]={p.x,p.y,p.rx,p.ry};memcpy(buf+6,axes,8);
  uint8_t crc=0;
  for(int i=2;i<14;i++){crc^=buf[i];for(int j=0;j<8;j++)crc=(crc<<1)^((crc&128)?7:0);}
  buf[14]=crc;
}
}
