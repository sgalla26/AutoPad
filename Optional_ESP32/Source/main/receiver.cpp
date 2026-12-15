// Optional original ESP32 (BR/EDR) to ESP32-S3 receiver.
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/uart.h"
#include "esp_event.h"
#include "nvs_flash.h"
#include "esp_hid_gap.h"
#include "esp_hidh.h"
#include "Sony.h"
#include <atomic>
#include <cstdio>
using namespace bridge;
static std::atomic<bool> busy{false};
static std::atomic<esp_hidh_dev_t*> current{nullptr};
static void onHid(void*,esp_event_base_t,int32_t id,void *raw){
  auto *e=(esp_hidh_event_data_t*)raw;
  if(id==ESP_HIDH_OPEN_EVENT){
    if(e->open.status==ESP_OK){
      current=e->open.dev;
      printf("Sony HID connected. Sending to S3 on GPIO25.\n");
    }else printf("HID connection failed. Retrying.\n");
    busy=false;
  }else if(id==ESP_HIDH_CLOSE_EVENT){
    if(current==e->close.dev){current=nullptr;uint8_t b[15];makeFrame(b,Pad{});uart_write_bytes(UART_NUM_1,b,15);}
    busy=false;
  }else if(id==ESP_HIDH_INPUT_EVENT && current==e->input.dev){
    Pad p;
    if(decodeSonyBT(p,e->input.report_id,e->input.data,e->input.length)){
      uint8_t b[15];makeFrame(b,p);uart_write_bytes(UART_NUM_1,b,15);
    }
  }
}
extern "C" void app_main(){
  ESP_ERROR_CHECK(nvs_flash_init());
  uart_config_t u{};u.baud_rate=115200;u.data_bits=UART_DATA_8_BITS;u.parity=UART_PARITY_DISABLE;
  u.stop_bits=UART_STOP_BITS_1;u.flow_ctrl=UART_HW_FLOWCTRL_DISABLE;u.source_clk=UART_SCLK_DEFAULT;
  ESP_ERROR_CHECK(uart_param_config(UART_NUM_1,&u));
  ESP_ERROR_CHECK(uart_set_pin(UART_NUM_1,25,-1,-1,-1));
  ESP_ERROR_CHECK(uart_driver_install(UART_NUM_1,256,512,0,nullptr,0));
  ESP_ERROR_CHECK(esp_hid_gap_init(HID_HOST_MODE));
  esp_hidh_config_t cfg{};cfg.callback=onHid;cfg.event_stack_size=6144;
  ESP_ERROR_CHECK(esp_hidh_init(&cfg));
  for(;;){
    vTaskDelay(pdMS_TO_TICKS(750));
    if(current||busy)continue;
    puts("Searching for Wireless Controller. Hold SHARE + PS.");
    esp_hid_scan_result_t *list=nullptr,*pick=nullptr;size_t count=0;
    esp_hid_scan(5,&count,&list);
    for(auto r=list;r;r=r->next){
      if(r->transport!=ESP_HID_TRANSPORT_BT||!r->name)continue;
      if(!strstr(r->name,"Wireless Controller")&&!strstr(r->name,"DualSense"))continue;
      if(!pick||r->rssi>pick->rssi)pick=r;
    }
    if(pick&&!current){
      busy=true;printf("Connecting to %s\n",pick->name);
      if(!esp_hidh_dev_open(pick->bda,pick->transport,0))busy=false;
      for(int i=0;i<200&&busy;i++)vTaskDelay(pdMS_TO_TICKS(100));
      busy=false;
    }
    if(list)esp_hid_scan_results_free(list);
  }
}
