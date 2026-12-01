#pragma once

#include <stdint.h>

#if defined(WOKWI_SIMULATION)
#if __has_include("secrets.h")
#include "secrets.h"
#endif
constexpr char kWifiSsid[] = "Wokwi-GUEST";
constexpr char kWifiPassword[] = "";
#if defined(CUIDA_WOKWI_RENDER)
constexpr char kApiUrl[] = "http://host.wokwi.internal:8080/api/v1/readings";
constexpr char kApiRootCA[] = "";
constexpr char kDeviceToken[] = "dev-token";
#elif defined(CUIDA_WOKWI_LOCAL)
#ifndef WOKWI_API_URL
#define WOKWI_API_URL "http://host.wokwi.internal:8000/api/v1/readings"
#endif
constexpr char kApiUrl[] = WOKWI_API_URL;
constexpr char kApiRootCA[] = "";
constexpr char kDeviceToken[] = "dev-token";
#else
#ifndef WOKWI_API_URL
#define WOKWI_API_URL "http://host.wokwi.internal:8000/api/v1/readings"
#endif
constexpr char kApiUrl[] = WOKWI_API_URL;
constexpr char kApiRootCA[] = "";
constexpr char kDeviceToken[] = "dev-token";
#endif
constexpr uint8_t kWifiChannel = 6;
constexpr char kDeviceId[] = "pulseira-01";
#else
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#ifndef DEVICE_API_ROOT_CA
#define DEVICE_API_ROOT_CA ""
#endif
constexpr char kWifiSsid[] = DEVICE_WIFI_SSID;
constexpr char kWifiPassword[] = DEVICE_WIFI_PASSWORD;
constexpr char kApiUrl[] = DEVICE_API_URL;
constexpr char kApiRootCA[] = DEVICE_API_ROOT_CA;
constexpr uint8_t kWifiChannel = 0;
constexpr char kDeviceToken[] = DEVICE_API_TOKEN;
constexpr char kDeviceId[] = "pulseira-01";
#endif
