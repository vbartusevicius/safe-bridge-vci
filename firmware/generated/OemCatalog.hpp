// AUTO-GENERATED from software/safebridge/oem/packs/ — DO NOT EDIT BY HAND.
// Regenerate with: python3 firmware/scripts/gen_oem_catalog.py
#pragma once

#include <cstddef>
#include <cstdint>

#include "safebridge/RelayPinMux.hpp"

namespace safebridge::oem {

inline constexpr size_t kBrandGroupCount = 20U;
inline constexpr size_t kPlatformPackCount = 37U;
inline constexpr size_t kTotalEcuCount = 395U;
inline constexpr size_t kTotalWorkflowCount = 1786U;

struct WmiBusRule {
  char wmi[4];
  uint16_t min_year;
  uint16_t max_year;
  BusMuxMode default_mux;
  const char* brand_id;
  const char* platform_id;
  bool is_brand_default;
};

inline constexpr WmiBusRule kWmiBusRules[198] = {
  {"19U", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"1C4", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_fca_sgw", true},
  {"1C6", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_fca_sgw", true},
  {"1FA", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"1FA", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"1FM", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"1FM", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"1FT", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"1FT", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"1G1", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1G1", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1G4", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1G4", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1G6", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1G6", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1GC", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1GC", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1GT", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1GT", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1GY", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"1GY", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"1HG", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"1LN", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"1LN", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"1N4", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"1V2", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"1V2", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"1V2", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"1VW", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"1VW", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"1VW", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"2C3", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_fca_sgw", true},
  {"2FM", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"2FM", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"2G1", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"2G1", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"2HG", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"2T3", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"3FA", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"3FA", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"3GC", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"3GC", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"3GT", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"3GT", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"3MW", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"3MW", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"3MW", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"3MZ", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mazda", "mazda_skyactiv_can", true},
  {"3PC", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"3VW", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"3VW", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"3VW", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"4JG", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"4JG", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"4S3", 2017U, 2027U, BusMuxMode::DefaultTripleCanFd, "subaru", "subaru_global_can", true},
  {"4S4", 2017U, 2027U, BusMuxMode::DefaultTripleCanFd, "subaru", "subaru_global_can", true},
  {"4T1", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"55S", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"55S", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"5J6", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"5J8", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"5LM", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"5LM", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"5N1", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"5NM", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"5TD", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"5UX", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"5UX", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"5UX", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"5XY", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"5YJ", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "tesla", "tesla_model_3_y_s_x", true},
  {"5YM", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"5YM", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"5YM", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"7JR", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"7JR", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"7JR", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"7MM", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mazda", "mazda_skyactiv_can", true},
  {"7SA", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "tesla", "tesla_model_3_y_s_x", true},
  {"JA3", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mitsubishi", "mitsubishi_can_uds", true},
  {"JA4", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mitsubishi", "mitsubishi_can_uds", true},
  {"JF1", 2017U, 2027U, BusMuxMode::DefaultTripleCanFd, "subaru", "subaru_global_can", true},
  {"JF2", 2017U, 2027U, BusMuxMode::DefaultTripleCanFd, "subaru", "subaru_global_can", true},
  {"JHM", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"JM1", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mazda", "mazda_skyactiv_can", true},
  {"JM3", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mazda", "mazda_skyactiv_can", true},
  {"JMB", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mitsubishi", "mitsubishi_can_uds", true},
  {"JMZ", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mazda", "mazda_skyactiv_can", true},
  {"JN1", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"JN8", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"JNK", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"JS2", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "suzuki", "suzuki_can_uds", true},
  {"JS3", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "suzuki", "suzuki_can_uds", true},
  {"JTD", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"JTE", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"JTH", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"JTJ", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"JTM", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"KM8", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"KMH", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"KMT", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"KNA", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"KND", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"LC0", 2021U, 2027U, BusMuxMode::DefaultTripleCanFd, "byd", "byd_e_platform_3", true},
  {"LGX", 2021U, 2027U, BusMuxMode::DefaultTripleCanFd, "byd", "byd_e_platform_3", true},
  {"LPE", 2021U, 2027U, BusMuxMode::DefaultTripleCanFd, "byd", "byd_e_platform_3", true},
  {"LPS", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"LPS", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"LPS", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"LRW", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "tesla", "tesla_model_3_y_s_x", true},
  {"LSG", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "mg_saic", "mg_saic_msp_ev", true},
  {"LSJ", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "mg_saic", "mg_saic_msp_ev", true},
  {"LVY", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"LVY", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"LVY", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"MA3", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "suzuki", "suzuki_can_uds", true},
  {"MMB", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "mitsubishi", "mitsubishi_can_uds", true},
  {"SAD", 2014U, 2027U, BusMuxMode::DoipOption1, "jlr", "jlr_d7_doip", true},
  {"SAJ", 2014U, 2027U, BusMuxMode::DoipOption1, "jlr", "jlr_d7_doip", true},
  {"SAL", 2014U, 2027U, BusMuxMode::DoipOption1, "jlr", "jlr_d7_doip", true},
  {"SB1", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "toyota", "toyota_tnga_hybrid_canfd", true},
  {"SHH", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "honda", "honda_can_uds", true},
  {"SJN", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"TMA", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"TMB", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"TMB", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"TMB", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"TSM", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "suzuki", "suzuki_can_uds", true},
  {"U5Y", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "hyundai_kia", "hyundai_kia_ice_hev_dct", false},
  {"UU1", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"VF1", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"VF3", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"VF7", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"VR3", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"VR7", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"VSK", 2015U, 2027U, BusMuxMode::DefaultTripleCanFd, "renault_nissan", "renault_nissan_cmf", true},
  {"VSS", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"VSS", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"VSS", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"VXK", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"W0L", 2007U, 2020U, BusMuxMode::GmSwCan, "gm", "gm_global_a_swcan", false},
  {"W0L", 2020U, 2027U, BusMuxMode::DoipOption2, "gm", "gm_global_b_ultium_doip", true},
  {"W0V", 2014U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_psa_emp2", false},
  {"W1K", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"W1K", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"W1N", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"W1N", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"W1V", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"W1V", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"WA1", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"WA1", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"WA1", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"WAU", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"WAU", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"WAU", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"WBA", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"WBA", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"WBA", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"WBS", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"WBS", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"WBS", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"WBY", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"WBY", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"WBY", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"WDB", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"WDB", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"WDC", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"WDC", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"WDD", 2007U, 2015U, BusMuxMode::DefaultTripleCanFd, "mercedes", "mercedes_w204_w212", false},
  {"WDD", 2015U, 2027U, BusMuxMode::DoipOption1, "mercedes", "mercedes_w205_w213_doip", true},
  {"WF0", 2011U, 2020U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_c1_cd4_mscan", false},
  {"WF0", 2020U, 2027U, BusMuxMode::DefaultTripleCanFd, "ford", "ford_fnv2_canfd", true},
  {"WMW", 2004U, 2012U, BusMuxMode::DefaultTripleCanFd, "bmw", "bmw_e_series", false},
  {"WMW", 2012U, 2019U, BusMuxMode::DoipOption1, "bmw", "bmw_f_series_enet", false},
  {"WMW", 2018U, 2027U, BusMuxMode::DoipOption1, "bmw", "bmw_g_u_series_doip", true},
  {"WP0", 2010U, 2020U, BusMuxMode::DefaultTripleCanFd, "porsche", "porsche_991_981_970_958", true},
  {"WP0", 2019U, 2027U, BusMuxMode::DoipOption1, "porsche", "porsche_992_9y0_taycan_doip", false},
  {"WP1", 2010U, 2020U, BusMuxMode::DefaultTripleCanFd, "porsche", "porsche_991_981_970_958", true},
  {"WP1", 2019U, 2027U, BusMuxMode::DoipOption1, "porsche", "porsche_992_9y0_taycan_doip", false},
  {"WVG", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"WVG", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"WVG", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"WVW", 2003U, 2014U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_pq35_pq46", false},
  {"WVW", 2013U, 2020U, BusMuxMode::DefaultTripleCanFd, "vag", "vag_mqb", false},
  {"WVW", 2020U, 2027U, BusMuxMode::DoipOption1, "vag", "vag_mqb_evo_sfd", true},
  {"XP7", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "tesla", "tesla_model_3_y_s_x", true},
  {"YSM", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"YSM", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"YSM", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"YV1", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"YV1", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"YV1", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"YV4", 1999U, 2009U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p2", false},
  {"YV4", 2007U, 2018U, BusMuxMode::DefaultTripleCanFd, "volvo", "volvo_p3", true},
  {"YV4", 2016U, 2027U, BusMuxMode::DoipOption1, "volvo", "volvo_spa_cma", false},
  {"ZAC", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_fca_sgw", true},
  {"ZAR", 2016U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_alfa_giorgio", false},
  {"ZFA", 2018U, 2027U, BusMuxMode::DefaultTripleCanFd, "stellantis", "stellantis_fca_sgw", true},
};

inline constexpr uint16_t decodeVinYear(const char* vin) {
  if (vin == nullptr) return 0U;
  for (size_t i = 0U; i < 10U; ++i) {
    if (vin[i] == '\0') return 0U;
  }
  const char c = vin[9];
  if (c >= '1' && c <= '9') return static_cast<uint16_t>(2000U + static_cast<uint16_t>(c - '0'));
  switch (c) {
    case 'Y': return 2000U;
    case 'A': return 2010U;
    case 'B': return 2011U;
    case 'C': return 2012U;
    case 'D': return 2013U;
    case 'E': return 2014U;
    case 'F': return 2015U;
    case 'G': return 2016U;
    case 'H': return 2017U;
    case 'J': return 2018U;
    case 'K': return 2019U;
    case 'L': return 2020U;
    case 'M': return 2021U;
    case 'N': return 2022U;
    case 'P': return 2023U;
    case 'R': return 2024U;
    case 'S': return 2025U;
    case 'T': return 2026U;
    case 'V': return 2027U;
    case 'W': return 2028U;
    case 'X': return 2029U;
    default: return 0U;
  }
}

inline constexpr const WmiBusRule* resolveVinBusRule(const char* vin) {
  if (vin == nullptr || vin[0] == '\0' || vin[1] == '\0' || vin[2] == '\0') return nullptr;
  const uint16_t yr = decodeVinYear(vin);
  const WmiBusRule* best = nullptr;
  int best_score = -1;
  for (const auto& r : kWmiBusRules) {
    if (vin[0] != r.wmi[0] || vin[1] != r.wmi[1] || vin[2] != r.wmi[2]) continue;
    if (yr != 0U && (yr < r.min_year || yr > r.max_year)) continue;
    int score = 100;
    if (yr != 0U) {
      const int span = static_cast<int>(r.max_year - r.min_year);
      score += (span < 25) ? (35 - span) : 10;
    }
    if (r.is_brand_default) score += 5;
    if (score > best_score) {
      best_score = score;
      best = &r;
    }
  }
  return best;
}

inline constexpr BusMuxMode resolveDefaultMuxForVin(const char* vin) {
  const WmiBusRule* r = resolveVinBusRule(vin);
  return (r != nullptr) ? r->default_mux : BusMuxMode::DefaultTripleCanFd;
}

}  // namespace safebridge::oem
