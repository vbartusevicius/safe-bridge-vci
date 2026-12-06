cmake_minimum_required(VERSION 3.22)
project(safebridge_vci_fw VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(safebridge_core STATIC
  src/WriteGuard.cpp
  src/RelayPinMux.cpp
  src/SnapshotVault.cpp
  src/UdsObdCodec.cpp
  src/DoipFrame.cpp
  src/PowerSleepManager.cpp
  src/SpiBridgeFrame.cpp
  src/Stm32An2606Flasher.cpp
)

target_include_directories(safebridge_core PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
  ${CMAKE_CURRENT_SOURCE_DIR}/generated
)

target_compile_options(safebridge_core PRIVATE
  -Wall
  -Wextra
  -Wpedantic
  -Werror
  -fno-exceptions
  -fno-rtti
)

option(SAFEBRIDGE_BUILD_TESTS "Build native sanitized host unit tests" ON)

if(SAFEBRIDGE_BUILD_TESTS)
  enable_testing()
  add_executable(test_safebridge_core tests/test_safebridge_core.cpp)
  target_link_libraries(test_safebridge_core PRIVATE safebridge_core)
  target_compile_options(test_safebridge_core PRIVATE
    -Wall -Wextra -Wpedantic -Werror
    -fsanitize=address,undefined
    -fno-omit-frame-pointer
  )
  target_link_options(test_safebridge_core PRIVATE
    -fsanitize=address,undefined
  )
  add_test(NAME safebridge_core_sanitized COMMAND test_safebridge_core)
endif()
