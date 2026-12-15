#pragma once
#include "Decode.h"
namespace bridge {
void publish(Source src,const Pad &p);
void drop(Source src);
bool preferred();
void usbHostTask(void*);
}
