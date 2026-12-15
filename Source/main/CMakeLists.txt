idf_component_register(SRCS "main.cpp" "Controller.cpp" "Usb.cpp" "Inputs.cpp" INCLUDE_DIRS "." REQUIRES arduino switch2_pro nvs usb esp_driver_usb_serial_jtag esp_driver_uart)
