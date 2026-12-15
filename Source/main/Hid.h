#pragma once
#include "Decode.h"
namespace bridge {
// Bounded report descriptor reader for generic desktop gamepads and joysticks.
// Keep independent bit cursors for split reports and ignore vendor data.
struct Hid {
  struct Field {uint16_t bit,usage; uint8_t id,width; int32_t lo,hi;};
  Field fields[56]; unsigned count=0; bool ids=false;
  bool parse(const uint8_t *p,size_t n){
    count=0;ids=false;
    struct Global {unsigned page,size,num,id;int32_t lo,hi;} g{},stack[4]{};
    unsigned depth=0,sp=0,usages[64]{},nu=0,minUse=0,offset[256]{};
    bool pad=false;
    for(size_t i=0;i<n;){
      uint8_t t=p[i++];if(t==254)return false;
      unsigned len=t&3;if(len==3)len=4;if(i+len>n)return false;
      uint32_t v=0;for(unsigned j=0;j<len;j++)v|=uint32_t(p[i++])<<(j*8);
      int32_t sv=len==1?int8_t(v):len==2?int16_t(v):int32_t(v);
      switch(t&252){
        case 4:g.page=v;break;case 20:g.lo=sv;break;case 36:g.hi=g.lo<0?sv:int32_t(v);break;
        case 116:g.size=v;break;case 148:g.num=v;break;
        case 132:if(!v||v>255)return false;g.id=v;ids=true;break;
        case 164:if(sp>=4)return false;stack[sp++]=g;break;
        case 180:if(!sp)return false;g=stack[--sp];break;
        case 8:if(nu<64)usages[nu++]=v;break;case 24:minUse=v;break;
        case 160:if(!depth)pad=g.page==1&&nu&&(usages[0]==4||usages[0]==5);depth++;break;
        case 192:if(!depth)return false;if(!--depth)pad=false;break;
        case 128:{
          if(g.size>64||g.num>512||offset[g.id]+g.size*g.num>8192)return false;
          for(unsigned j=0;j<g.num;++j){
            auto bit=offset[g.id];offset[g.id]+=g.size;
            if(!pad||(v&7)!=2||!g.size||g.size>16||count>=56)continue;
            unsigned u=j<nu?usages[j]:minUse+j;
            if(g.page==9&&u>=1&&u<=14)u+=256;
            else if(g.page!=1||u<48||u>57)continue;
            fields[count++]={uint16_t(bit),uint16_t(u),uint8_t(g.id),uint8_t(g.size),g.lo,g.hi};
          }break;
        }
      }
      if((t&12)==0){nu=0;minUse=0;}
    }return count!=0;
  }
  bool decode(Pad &s,const uint8_t *p,size_t n)const{
    if(!n)return false;
    unsigned id=ids?*p++:0;if(ids)--n;
    static constexpr Key buttons[]={South,East,West,North,L,R,ZL,ZR,Minus,Plus,LS,RS,Home,Capture};
    Pad next=s;bool used=false;
    bool hasRx=false,hasRy=false;
    for(unsigned i=0;i<count;++i){hasRx|=fields[i].usage==51;hasRy|=fields[i].usage==52;}
    for(unsigned i=0;i<count;++i){
      auto f=fields[i];if(f.id!=id)continue;
      if(size_t(f.bit+f.width)>8*n)return false;
      int val=0;for(int j=0;j<f.width;j++){unsigned k=f.bit+j;val|=((p[k/8]>>(k%8))&1)<<j;}
      if(f.lo<0&&(val&(1<<(f.width-1))))val-=1<<f.width;
      used=true;
      if(f.usage>256){Key k=buttons[f.usage-257];next.keys&=~k;next.put(k,val);continue;}
      if(f.usage==57){next.keys&=~(Up|Down|Left|Right);next.hat(unsigned(val)-unsigned(f.lo));continue;}
      if(f.hi<=f.lo||val<f.lo||val>f.hi)continue;
      int a=int((int64_t(val)-f.lo)*65534/(int64_t(f.hi)-f.lo))-32767;
      switch(f.usage){
        case 48:next.x=a;break;case 49:next.y=-a;break;
        case 51:next.rx=a;break;case 52:next.ry=-a;break;
        case 50:if(!hasRx)next.rx=a;else{next.keys&=~ZL;next.put(ZL,a>-26000);}break;
        case 53:if(!hasRy)next.ry=-a;else{next.keys&=~ZR;next.put(ZR,a>-26000);}break;
      }
    }if(used)s=next;return used;
  }
};
}
