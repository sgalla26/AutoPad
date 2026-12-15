#pragma once
#include "components/switch2_pro/include/switch2_pro_report.hpp"
bool startController();
bool controllerConnected();
bool controllerStreaming();
void wakeController();
void sendControllerInput(const espp::switch2::Pro2InputReport &input);
