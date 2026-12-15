#include "Inputs.h"
#include "../Controller.h"
#include "NimBLEDevice.h"
#include "driver/usb_serial_jtag.h"
#include "esp_timer.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include <atomic>
#include <cstdio>
namespace bridge {
namespace {
portMUX_TYPE mutex=portMUX_INITIALIZER_UNLOCKED;
struct Slot { Pad pad;bool active=false;uint32_t at=0; };
Slot slots[5];
bool aux=false;
std::atomic<bool> pairNow{false};
uint32_t ms(){return esp_timer_get_time()/1000;}
void pauseMs(int n){vTaskDelay(pdMS_TO_TICKS(n));}
bool pc=false;
class ClientEvents:public NimBLEClientCallbacks{
  void onDisconnect(NimBLEClient*,int)override{drop(Radio);}
};
void notify(NimBLERemoteCharacteristic*,uint8_t *p,size_t n,bool){
  Pad s;if(xboxBle(s,p,n))publish(Radio,s);
}
bool attach(NimBLEClient *c,const NimBLEAddress &addr){
  // Use SMP only for the outgoing Xbox link. Switch 2 handles its own keys.
  NimBLEDevice::setSecurityAuth(true,false,true);
  bool ok=c->connect(addr);
  if(ok&&!c->getConnInfo().isEncrypted())ok=c->secureConnection();
  NimBLEDevice::setSecurityAuth(false,false,false);
  if(!ok||!c->isConnected())return false;
  auto service=c->getService(NimBLEUUID(uint16_t(0x1812)));if(!service)return false;
  bool subscribed=false;
  for(auto ch:service->getCharacteristics(true)){
    if(ch->canNotify() && ch->getUUID()==NimBLEUUID(uint16_t(0x2a4d)))
      subscribed|=ch->subscribe(true,notify,true);
  }
  return subscribed;
}
void wireless(void*){
  static ClientEvents events;
  auto scan=NimBLEDevice::getScan();auto c=NimBLEDevice::createClient();
  if(!scan||!c){vTaskDelete(nullptr);return;}
  c->setClientCallbacks(&events,false);c->setConnectTimeout(4500);
  c->setConnectionParams(12,24,0,250);
  scan->setActiveScan(true);scan->setInterval(75);scan->setWindow(32);scan->setMaxResults(24);
  uint32_t search=ms();bool force=false;
  for(;;){
    pauseMs(300);
    if(pairNow.exchange(false)){
      search=ms();force=true;
      if(c->isConnected()){c->disconnect();continue;}
    }
    if(c->isConnected())continue;
    drop(Radio);
    if(!controllerStreaming()||preferred())continue;
    if(ms()-search>60000)force=false;
    auto results=scan->getResults(1400,false);
    int best=-1,score=-10000;
    for(int i=0;i<results.getCount();++i){
      auto ad=results.getDevice(i);if(!ad||!ad->isConnectable())continue;
      auto m=ad->getManufacturerData();
      bool msft=m.size()>=3&&uint8_t(m[0])==6&&m[1]==0;
      bool xbox=ad->getName().find("Xbox")!=std::string::npos ||
        (msft&&ad->getAppearance()==964);
      if(!xbox)continue;
      bool known=NimBLEDevice::isBonded(ad->getAddress());
      bool sync=msft&&m[2]==3;
      if(!known&&!sync&&!force)continue;
      int rank=ad->getRSSI()+(sync?500:known?200:0);
      if(rank>score){best=i;score=rank;}
    }
    if(best>=0&&!preferred()&&controllerStreaming()){
      auto addr=results.getDevice(best)->getAddress();
      printf("Xbox BLE: connecting\n");
      if(attach(c,addr)){printf("Xbox BLE: subscribed\n");force=false;}
      else {printf("Xbox BLE: connection failed\n");if(c->isConnected())c->disconnect();}
    }
    scan->clearResults();pauseMs(850);
  }
}
}
void publish(Source src,const Pad &p){
  auto now=ms();portENTER_CRITICAL(&mutex);slots[src]={p,true,now};portEXIT_CRITICAL(&mutex);
}
void drop(Source src){portENTER_CRITICAL(&mutex);slots[src]={};portEXIT_CRITICAL(&mutex);}
bool preferred(){
  portENTER_CRITICAL(&mutex);bool b=slots[Classic].active||slots[Usb].active||slots[Relay].active;portEXIT_CRITICAL(&mutex);return b;
}
void enterPairing(){pairNow=true;}
void startInputs(){
  // RX only. Idle pulled high, safe to leave disconnected on an unused pin.
  uart_config_t u{};u.baud_rate=115200;u.data_bits=UART_DATA_8_BITS;u.parity=UART_PARITY_DISABLE;
  u.stop_bits=UART_STOP_BITS_1;u.flow_ctrl=UART_HW_FLOWCTRL_DISABLE;u.source_clk=UART_SCLK_DEFAULT;
  aux=uart_param_config(UART_NUM_1,&u)==ESP_OK &&
      uart_set_pin(UART_NUM_1,-1,18,-1,-1)==ESP_OK &&
      uart_driver_install(UART_NUM_1,1024,0,0,nullptr,0)==ESP_OK;
  if(aux)gpio_pullup_en(GPIO_NUM_18);
  pauseMs(1100);pc=usb_serial_jtag_is_connected();
  if(pc){
    usb_serial_jtag_driver_config_t cfg{};cfg.rx_buffer_size=1024;cfg.tx_buffer_size=256;
    if(!usb_serial_jtag_is_driver_installed()&&usb_serial_jtag_driver_install(&cfg)!=ESP_OK)pc=false;
    printf("PC relay mode = %d\n",pc);
  }else if(xTaskCreate(usbHostTask,"pad_usb",8192,nullptr,5,nullptr)!=pdPASS)printf("USB task failed\n");
  if(xTaskCreate(wireless,"pad_radio",9216,nullptr,3,nullptr)!=pdPASS)printf("BLE task failed\n");
}
Source readPad(Pad &p){
  if(pc){
    static Framer f;uint8_t b[120];int n=usb_serial_jtag_read_bytes(b,sizeof b,0);
    for(int i=0;i<n;i++){Pad v;if(f.feed(b[i],v))publish(Relay,v);}
  }
  if(aux){
    static Framer uartFrames;uint8_t b[120];int n=uart_read_bytes(UART_NUM_1,b,sizeof b,0);
    for(int i=0;i<n;i++){Pad v;if(uartFrames.feed(b[i],v))publish(Classic,v);}
  }
  auto now=ms();Source selected=Idle;
  portENTER_CRITICAL(&mutex);
  auto &c=slots[Classic];if(c.active&&int32_t(now-c.at)>300)c.active=false;
  auto &r=slots[Relay];if(r.active&&int32_t(now-r.at)>220)r.active=false;
  for(int i=Usb;i>Idle;--i)if(slots[i].active){selected=Source(i);break;}
  p=slots[selected].pad;
  portEXIT_CRITICAL(&mutex);
  static uint32_t sent=0;
  if(pc && now-sent>=500){
    sent=now;char msg[60];
    int n=snprintf(msg,sizeof msg,"PAD3 switch=%d input=%d\n",controllerStreaming(),int(selected));
    usb_serial_jtag_write_bytes(msg,n,0);
  }
  return selected;
}
}
