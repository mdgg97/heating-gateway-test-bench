// Pinbelegung Gateway HGW-100 (siehe docs/esp32.md, Abschnitt 4)
#pragma once

#if defined(HGW_BOARD_DEVKITC)
// ---- ESP32-DevKitC V4 / ESP32-WROOM-32E ---------------------------------
// M-Bus-Master-Pegelwandler (TTL 3,3 V), UART1, 2400 Bd 8E1
#define PIN_MBUS_TX        17
#define PIN_MBUS_RX        16   // bei WROVER-Modulen belegt (PSRAM) -> nicht verwenden!
// RS-485 Heizungsregler (Modbus RTU), UART2
#define PIN_RS485_TX       25
#define PIN_RS485_RX       26
#define PIN_RS485_DE       27   // DE + /RE gebrueckt; UART_MODE_RS485_HALF_DUPLEX (RTS)
// I2C (RTC/Display/Erweiterungen)
#define PIN_I2C_SDA        21
#define PIN_I2C_SCL        22
// 1-Wire DS18B20 Raumtemperatur (fuer RL-Zustand), 4,7 kOhm Pull-up auf 3V3
#define PIN_ONEWIRE         4
// Status-LED (330 Ohm nach GND) und Service-Taster (nach GND, interner Pull-up)
#define PIN_LED_STATUS     23
#define PIN_BTN_SERVICE    32
// M-Bus-Kurzschluss-/Ueberlastmeldung des Pegelwandlers (falls vorhanden), nur Eingang
#define PIN_MBUS_FAULT     34   // GPIO34..39: nur Eingang, KEIN interner Pull-up

#elif defined(HGW_BOARD_POE_ISO)
// ---- Olimex ESP32-POE-ISO ------------------------------------------------
// Ethernet LAN8720 (fest verdrahtet, NICHT anderweitig benutzen):
//   RMII TXD0=19 TX_EN=21 TXD1=22 RXD0=25 RXD1=26 CRS_DV=27,
//   MDC=23 MDIO=18, REF_CLK=GPIO17 (Ausgang), PHY-Power=GPIO12, PHY-Adresse 0
#define ETH_PHY_ADDR        0
#define ETH_PIN_MDC        23
#define ETH_PIN_MDIO       18
#define ETH_PIN_POWER      12
// M-Bus-Master ueber UEXT (UEXT-3 TXD, UEXT-4 RXD), UART1
#define PIN_MBUS_TX         4
#define PIN_MBUS_RX        36   // nur Eingang; Pull-up auf dem Board
// RS-485 ueber Erweiterungsleiste, UART2
#define PIN_RS485_TX       33
#define PIN_RS485_RX       32
#define PIN_RS485_DE       14   // nur ohne SD-Karte (GPIO14 = SD-CLK)! Sonst Auto-Direction-Transceiver
// I2C ueber UEXT (UEXT-6 SDA, UEXT-5 SCL), Pull-ups auf dem Board
#define PIN_I2C_SDA        13
#define PIN_I2C_SCL        16
// 1-Wire Raumfuehler
#define PIN_ONEWIRE        15   // nur ohne SD-Karte (GPIO15 = SD-CMD)
// Taster BUT1 auf dem Board
#define PIN_BTN_SERVICE    34

#else
#error "Board waehlen: -DHGW_BOARD_DEVKITC=1 oder -DHGW_BOARD_POE_ISO=1"
#endif

// Busparameter
#define MBUS_BAUD          2400   // EN 13757-2: 300/2400/9600 Bd, 8 Datenbits, gerade Paritaet, 1 Stopp
#define MBUS_RESP_TIMEOUT_MS 200  // Slave antwortet in 11 Bitzeiten .. 330 Bitzeiten + 50 ms (= 187,5 ms @ 2400 Bd)
#define RS485_BAUD         19200  // Modbus RTU, 8E1 (Modbus-Standardparitaet: gerade)
