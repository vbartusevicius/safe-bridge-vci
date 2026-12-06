// AUTO-GENERATED from hardware/product/spec.yaml — DO NOT EDIT BY HAND.
// Regenerate with: python3 firmware/scripts/gen_board_pins.py
#pragma once

#include <cstdint>

namespace safebridge::board {

inline constexpr const char* kProductName = "SafeBridge VCI";
inline constexpr const char* kBoardRevision = "RevA";
inline constexpr const char* kMcuPart = "STM32H735VGT6";

enum class GpioPort : uint8_t { A = 0, B, C, D, E, F, G, H, I, J, K };

struct PinDef {
  uint8_t lqfp_pin;
  GpioPort port;
  uint8_t pin_num;
};

// Safety & electrical contracts synced 1:1 with hardware/product/spec.yaml
inline constexpr uint32_t kVbatOperatingMinMv = 6000;
inline constexpr uint32_t kVbatOperatingMaxMv = 32000;
inline constexpr uint32_t kVbatWriteMinMv = 12400;
inline constexpr uint32_t kVbatSagMaxMvPer100Ms = 300;
inline constexpr uint32_t kStationaryMaxSpeedKmh = 0;
inline constexpr uint32_t kEvSleepMaxUa = 500;

// Generated STM32H723VGT6 / STM32H735VGT6 LQFP-100 GPIO map
inline constexpr PinDef kPin_FLASH_SCK{1U, GpioPort::E, 2U};  // PE2
inline constexpr PinDef kPin_ESP_SPI_NSS{2U, GpioPort::E, 3U};  // PE3
inline constexpr PinDef kPin_FLASH_NCS{3U, GpioPort::E, 4U};  // PE4
inline constexpr PinDef kPin_FLASH_MISO{4U, GpioPort::E, 5U};  // PE5
inline constexpr PinDef kPin_FLASH_MOSI{5U, GpioPort::E, 6U};  // PE6
inline constexpr PinDef kPin_BTN_WAKE_N{7U, GpioPort::C, 13U};  // PC13
inline constexpr PinDef kPin_OSC32_IN{8U, GpioPort::C, 14U};  // PC14
inline constexpr PinDef kPin_OSC32_OUT{9U, GpioPort::C, 15U};  // PC15
inline constexpr PinDef kPin_HSE_25M_IN{12U, GpioPort::H, 0U};  // PH0
inline constexpr PinDef kPin_HSE_25M_OUT{13U, GpioPort::H, 1U};  // PH1
inline constexpr PinDef kPin_ESP_PWR_EN{15U, GpioPort::C, 0U};  // PC0
inline constexpr PinDef kPin_ETH_MDC{16U, GpioPort::C, 1U};  // PC1
inline constexpr PinDef kPin_VBAT_DIV_EN{17U, GpioPort::C, 2U};  // PC2_C
inline constexpr PinDef kPin_ETH_PHY_RST_N{18U, GpioPort::C, 3U};  // PC3_C
inline constexpr PinDef kPin_ADC_VBAT_SENSE{22U, GpioPort::A, 0U};  // PA0
inline constexpr PinDef kPin_ETH_REF_CLK{23U, GpioPort::A, 1U};  // PA1
inline constexpr PinDef kPin_ETH_MDIO{24U, GpioPort::A, 2U};  // PA2
inline constexpr PinDef kPin_ADC_VBAT_RIPPLE{25U, GpioPort::A, 3U};  // PA3
inline constexpr PinDef kPin_ADC_DOIP_PIN8{28U, GpioPort::A, 4U};  // PA4
inline constexpr PinDef kPin_ADC_PIN1_IGN{29U, GpioPort::A, 5U};  // PA5
inline constexpr PinDef kPin_ADC_BOARD_TEMP{30U, GpioPort::A, 6U};  // PA6
inline constexpr PinDef kPin_ETH_CRS_DV{31U, GpioPort::A, 7U};  // PA7
inline constexpr PinDef kPin_ETH_RXD0{32U, GpioPort::C, 4U};  // PC4
inline constexpr PinDef kPin_ETH_RXD1{33U, GpioPort::C, 5U};  // PC5
inline constexpr PinDef kPin_CAN1_STB{34U, GpioPort::B, 0U};  // PB0
inline constexpr PinDef kPin_CAN2_STB{35U, GpioPort::B, 1U};  // PB1
inline constexpr PinDef kPin_BOOT1_GND{36U, GpioPort::B, 2U};  // PB2
inline constexpr PinDef kPin_ESP_EN{37U, GpioPort::E, 7U};  // PE7
inline constexpr PinDef kPin_ESP_IRQ{38U, GpioPort::E, 8U};  // PE8
inline constexpr PinDef kPin_J1850_RX_CAP{39U, GpioPort::E, 9U};  // PE9
inline constexpr PinDef kPin_ESP_BOOT_N{40U, GpioPort::E, 10U};  // PE10
inline constexpr PinDef kPin_J1850_TX_DRV{41U, GpioPort::E, 11U};  // PE11
inline constexpr PinDef kPin_J1850_MODE_PWM{42U, GpioPort::E, 12U};  // PE12
inline constexpr PinDef kPin_LED_RGB_DIN{43U, GpioPort::E, 13U};  // PE13
inline constexpr PinDef kPin_USB_VBUS_SENSE{44U, GpioPort::E, 14U};  // PE14
inline constexpr PinDef kPin_J1850_PWR_EN{45U, GpioPort::E, 15U};  // PE15
inline constexpr PinDef kPin_BUZZER_PWM{46U, GpioPort::B, 10U};  // PB10
inline constexpr PinDef kPin_ETH_TX_EN{47U, GpioPort::B, 11U};  // PB11
inline constexpr PinDef kPin_ETH_TXD0{51U, GpioPort::B, 12U};  // PB12
inline constexpr PinDef kPin_ETH_TXD1{52U, GpioPort::B, 13U};  // PB13
inline constexpr PinDef kPin_ESP_SPI_MISO{53U, GpioPort::B, 14U};  // PB14
inline constexpr PinDef kPin_ESP_SPI_MOSI{54U, GpioPort::B, 15U};  // PB15
inline constexpr PinDef kPin_RLY_K1_DOIP_OPT1{55U, GpioPort::D, 8U};  // PD8
inline constexpr PinDef kPin_RLY_K2_DOIP_OPT2{56U, GpioPort::D, 9U};  // PD9
inline constexpr PinDef kPin_RLY_K3_DOIP_TX{57U, GpioPort::D, 10U};  // PD10
inline constexpr PinDef kPin_FEPS_18V_EN{58U, GpioPort::D, 11U};  // PD11
inline constexpr PinDef kPin_FDCAN3_RX{59U, GpioPort::D, 12U};  // PD12
inline constexpr PinDef kPin_FDCAN3_TX{60U, GpioPort::D, 13U};  // PD13
inline constexpr PinDef kPin_DOIP_ACT_5V_EN{61U, GpioPort::D, 14U};  // PD14
inline constexpr PinDef kPin_CAN3_SWCAN_SEL{62U, GpioPort::D, 15U};  // PD15
inline constexpr PinDef kPin_LLINE_TX{63U, GpioPort::C, 6U};  // PC6
inline constexpr PinDef kPin_LLINE_RX{64U, GpioPort::C, 7U};  // PC7
inline constexpr PinDef kPin_LLINE_SLP_N{65U, GpioPort::C, 8U};  // PC8
inline constexpr PinDef kPin_KLINE_PULLUP_EN{66U, GpioPort::C, 9U};  // PC9
inline constexpr PinDef kPin_ETH_MCO_25M{67U, GpioPort::A, 8U};  // PA8
inline constexpr PinDef kPin_ESP_UART_TX{68U, GpioPort::A, 9U};  // PA9
inline constexpr PinDef kPin_ESP_UART_RX{69U, GpioPort::A, 10U};  // PA10
inline constexpr PinDef kPin_USB_FS_DM{70U, GpioPort::A, 11U};  // PA11
inline constexpr PinDef kPin_USB_FS_DP{71U, GpioPort::A, 12U};  // PA12
inline constexpr PinDef kPin_SWDIO{72U, GpioPort::A, 13U};  // PA13
inline constexpr PinDef kPin_SWCLK{76U, GpioPort::A, 14U};  // PA14
inline constexpr PinDef kPin_DOIP_SENSE_EN{77U, GpioPort::A, 15U};  // PA15
inline constexpr PinDef kPin_SWCAN_MODE0{78U, GpioPort::C, 10U};  // PC10
inline constexpr PinDef kPin_SWCAN_MODE1{79U, GpioPort::C, 11U};  // PC11
inline constexpr PinDef kPin_MAIN_5V_BUCK_EN{80U, GpioPort::C, 12U};  // PC12
inline constexpr PinDef kPin_FDCAN1_RX{81U, GpioPort::D, 0U};  // PD0
inline constexpr PinDef kPin_FDCAN1_TX{82U, GpioPort::D, 1U};  // PD1
inline constexpr PinDef kPin_CAN3_TERM_120_EN{83U, GpioPort::D, 2U};  // PD2
inline constexpr PinDef kPin_ESP_SPI_SCK{84U, GpioPort::D, 3U};  // PD3
inline constexpr PinDef kPin_KLINE_SLP_N{85U, GpioPort::D, 4U};  // PD4
inline constexpr PinDef kPin_KLINE_TX{86U, GpioPort::D, 5U};  // PD5
inline constexpr PinDef kPin_KLINE_RX{87U, GpioPort::D, 6U};  // PD6
inline constexpr PinDef kPin_P3V3_MAIN_EN{88U, GpioPort::D, 7U};  // PD7
inline constexpr PinDef kPin_SWO{89U, GpioPort::B, 3U};  // PB3
inline constexpr PinDef kPin_FLASH_WP_N{90U, GpioPort::B, 4U};  // PB4
inline constexpr PinDef kPin_FDCAN2_RX{91U, GpioPort::B, 5U};  // PB5
inline constexpr PinDef kPin_FDCAN2_TX{92U, GpioPort::B, 6U};  // PB6
inline constexpr PinDef kPin_CAN3_STB{93U, GpioPort::B, 7U};  // PB7
inline constexpr PinDef kPin_CAN1_TERM_120_EN{95U, GpioPort::B, 8U};  // PB8
inline constexpr PinDef kPin_CAN2_TERM_120_EN{96U, GpioPort::B, 9U};  // PB9
inline constexpr PinDef kPin_FLASH_HOLD_N{97U, GpioPort::E, 0U};  // PE0
inline constexpr PinDef kPin_TEST_LOOPBACK_EN{98U, GpioPort::E, 1U};  // PE1

}  // namespace safebridge::board
