#include <initializer_list>
#include "esp_intr_alloc.h"
#include "Inputs.h"
#include "Hid.h"
#include "usb/usb_host.h"
#include <cstring>
#include <cstdio>
namespace bridge {
namespace {
enum Model{None,Gip,X360,DS4,DS5,Generic};
struct Device{
  usb_device_handle_t dev=nullptr;
  usb_transfer_t *in=nullptr,*out=nullptr,*ctrl=nullptr;
  bool ds4dongle=false,claimed=false,reading=false,writing=false,fetching=false,closing=false;
  Model kind=None;
  uint8_t iface=0,ep=0,tx=0,seq=1;
  int mps=0,descSize=0,init=0;
  Pad pad{}; Hid hid{};
};
Device d;
usb_host_client_handle_t client;
uint8_t pending;
void event(const usb_host_client_event_msg_t *m,void*){
  if(m->event==USB_HOST_CLIENT_EVENT_NEW_DEV)pending=m->new_dev.address;
  if(m->event==USB_HOST_CLIENT_EVENT_DEV_GONE&&m->dev_gone.dev_hdl==d.dev){
    d.closing=true;drop(Usb);
  }
}
void writeDone(usb_transfer_t*){d.writing=false;}
void send(const uint8_t *p,int n){
  if(d.writing||!d.out||d.closing)return;
  memcpy(d.out->data_buffer,p,n);d.out->num_bytes=n;
  d.writing=usb_host_transfer_submit(d.out)==ESP_OK;
}
void readDone(usb_transfer_t *t){
  d.reading=false;
  if(d.closing)return;
  if(t->status!=USB_TRANSFER_STATUS_COMPLETED){d.closing=true;drop(Usb);return;}
  const uint8_t *p=t->data_buffer;size_t n=t->actual_num_bytes;bool ok=false;
  if(d.ds4dongle&&(n<32||(p[31]&4))){drop(Usb);return;}
  switch(d.kind){
    case Gip:
      if(n>=4&&p[0]==2)d.init=0;
      if(n>=6&&p[0]==7&&(p[1]&0x10)){
        uint8_t ack[]={1,0x20,p[2],9,0,7,0x20,2,0,0,0,0,0};send(ack,sizeof ack);
      }
      ok=xboxUsb(d.pad,p,n,true);break;
    case X360:ok=xboxUsb(d.pad,p,n,false);break;
    case DS4:case DS5:ok=sony(d.pad,p,n,d.kind==DS5);break;
    case Generic:ok=d.hid.decode(d.pad,p,n);break;
    default:break;
  }
  if(ok)publish(Usb,d.pad);
}
void descDone(usb_transfer_t *t){
  d.fetching=false;
  if(t->status!=USB_TRANSFER_STATUS_COMPLETED||t->actual_num_bytes<=8||
      !d.hid.parse(t->data_buffer+8,t->actual_num_bytes-8))d.closing=true;
}
bool openPad(uint8_t addr){
  if(usb_host_device_open(client,addr,&d.dev)!=ESP_OK)return false;
  const usb_device_desc_t *dd=nullptr;const usb_config_desc_t *cfg=nullptr;
  if(usb_host_get_device_descriptor(d.dev,&dd)!=ESP_OK||
     usb_host_get_active_config_descriptor(d.dev,&cfg)!=ESP_OK)return false;
  printf("USB %04x:%04x\n",dd->idVendor,dd->idProduct);
  const uint8_t *base=reinterpret_cast<const uint8_t*>(cfg);
  for(int i=0;i+2<=cfg->wTotalLength;){
    auto p=base+i;int len=p[0];if(len<2||i+len>cfg->wTotalLength)return false;i+=len;
    if(p[1]==4&&len>=9){
      if(d.ep)break;
      d.kind=None;d.iface=p[2];d.descSize=0;d.tx=0;
      if(p[3]!=0)continue;
      if(p[5]==255&&p[6]==71&&p[7]==208&&p[2]==0)d.kind=Gip;
      if(dd->idVendor==0x20d6&&dd->idProduct==0x2062&&p[2]==0)d.kind=Gip;
      if(p[5]==255&&p[6]==93&&p[7]==1)d.kind=X360;
      if(p[5]==3&&p[6]==0&&p[7]==0){
        d.kind=Generic;
        if(dd->idVendor==0x054c){
          if(dd->idProduct==0x0ba0){d.ds4dongle=true;d.kind=DS4;}
          if(dd->idProduct==0x05c4||dd->idProduct==0x09cc)d.kind=DS4;
          if(dd->idProduct==0x0ce6||dd->idProduct==0x0df2)d.kind=DS5;
        }
      }
    }else if(d.kind!=None&&p[1]==33&&len>=9&&p[6]==34)d.descSize=wordAt(p+7);
    else if(d.kind!=None&&p[1]==5&&len>=7&&(p[3]&3)==3){
      if((p[2]&128)&&!d.ep){d.ep=p[2];d.mps=wordAt(p+4)&2047;}
      if(!(p[2]&128))d.tx=p[2];
    }
  }
  if(!d.ep||d.mps<1||d.mps>64||usb_host_interface_claim(client,d.dev,d.iface,0)!=ESP_OK)return false;
  d.claimed=true;
  if(usb_host_transfer_alloc(d.mps,0,&d.in)!=ESP_OK)return false;
  d.in->device_handle=d.dev;d.in->bEndpointAddress=d.ep;d.in->callback=readDone;d.in->num_bytes=d.mps;
  if(d.kind==Gip){
    if(!d.tx||usb_host_transfer_alloc(64,0,&d.out)!=ESP_OK)return false;
    d.out->device_handle=d.dev;d.out->bEndpointAddress=d.tx;d.out->callback=writeDone;
  }
  if(d.kind==Generic){
    if(d.descSize<1||d.descSize>1024||usb_host_transfer_alloc(1032,0,&d.ctrl)!=ESP_OK)return false;
    auto t=d.ctrl;t->device_handle=d.dev;t->callback=descDone;t->bEndpointAddress=0;
    uint8_t req[]={0x81,6,0,34,d.iface,0,uint8_t(d.descSize),uint8_t(d.descSize>>8)};
    memcpy(t->data_buffer,req,8);
    int m=dd->bMaxPacketSize0;if(!m)return false;
    t->num_bytes=8+((d.descSize+m-1)/m)*m;
    d.fetching=usb_host_transfer_submit_control(client,t)==ESP_OK;return d.fetching;
  }
  return true;
}
void service(){
  if(!d.dev&&pending){auto a=pending;pending=0;if(!openPad(a))d.closing=true;}
  if(!d.dev)return;
  if(d.closing){
    drop(Usb);
    if(d.reading||d.writing||d.fetching)return;
    if(d.claimed)usb_host_interface_release(client,d.dev,d.iface);
    for(auto t:{d.in,d.out,d.ctrl})if(t)usb_host_transfer_free(t);
    usb_host_device_close(client,d.dev);d=Device{};return;
  }
  if(d.fetching)return;
  if(!d.reading){d.reading=usb_host_transfer_submit(d.in)==ESP_OK;if(!d.reading)d.closing=true;}
  if(d.kind==Gip&&!d.writing&&d.init<3){
    uint8_t seq=d.seq++;
    const uint8_t power[]={5,32,seq,1,0},led[]={10,32,seq,3,0,1,20},ready[]={6,32,seq,2,1,0};
    if(!d.init)send(power,sizeof power);
    else if(d.init==1)send(led,sizeof led);
    else send(ready,sizeof ready);
    if(d.writing)++d.init;
  }
}
}
void usbHostTask(void*){
  usb_host_config_t host{};host.intr_flags=ESP_INTR_FLAG_LEVEL1;
  usb_host_client_config_t cfg{};cfg.max_num_event_msg=8;cfg.async.client_event_callback=event;
  if(usb_host_install(&host)!=ESP_OK||usb_host_client_register(&cfg,&client)!=ESP_OK){
    printf("USB host unavailable\n");vTaskDelete(nullptr);return;
  }
  printf("USB controller port ready\n");
  for(;;){
    uint32_t events=0;
    usb_host_lib_handle_events(0,&events);
    usb_host_client_handle_events(client,pdMS_TO_TICKS(2));service();
  }
}
}
