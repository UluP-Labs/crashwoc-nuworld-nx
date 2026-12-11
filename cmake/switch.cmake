# Nintendo Switch homebrew (devkitA64 + libnx), configured with -DCMAKE_TOOLCHAIN_FILE=$DEVKITPRO/cmake/Switch.cmake.
# GCC builds the port; the decomp units go through clang (tools/nxcc.py), as their flags and softdouble.py need.
# SDL3 is sdl3-nx, installed beforehand: -DCMAKE_PREFIX_PATH=<its prefix>.

set(NW_SWITCH ON)
set(NUWORLD_SYSTEM_SDL3 ON CACHE BOOL "" FORCE)
set(NUWORLD_TESTS OFF CACHE BOOL "" FORCE)
set(NUWORLD_FUZZ OFF CACHE BOOL "" FORCE)
set(NUWORLD_SANITIZE OFF CACHE BOOL "" FORCE)
add_compile_definitions(NW_SWITCH)

# The port's own version: releases are tagged switch-v<this> (the workflow refuses a tag that differs), the updater
# compares it with the newest release, and the homebrew menu shows it. -DNW_PORT_VERSION=1.2.9 makes a test build that
# takes the newest release for an update.
if(NOT NW_PORT_VERSION)
  set(NW_PORT_VERSION "1.5")
endif()
add_compile_definitions(NW_PORT_VERSION="${NW_PORT_VERSION}")

if(NOT DEFINED ENV{DEVKITPRO})
  set(ENV{DEVKITPRO} /opt/devkitpro)
endif()
set(NW_DKP $ENV{DEVKITPRO})
find_program(NW_NX_CLANG NAMES clang-22 clang REQUIRED)
find_program(NW_NACPTOOL nacptool HINTS ${NW_DKP}/tools/bin REQUIRED)
find_program(NW_ELF2NRO elf2nro HINTS ${NW_DKP}/tools/bin REQUIRED)

# Launchers for the decomp targets (cmake/decomp.cmake), set once Python3 is found there.
macro(nw_switch_launchers)
  set(NW_NX_CC "${Python3_EXECUTABLE};${CMAKE_CURRENT_SOURCE_DIR}/tools/nxcc.py")
  set(NW_NX_SOFTDOUBLE "${Python3_EXECUTABLE};${CMAKE_CURRENT_SOURCE_DIR}/tools/nxcc.py;--softdouble")
endmacro()

# NuWorld.nro next to the ELF: the app's name, author and version, and its icon.
function(nw_switch_nro target)
  set(nacp ${CMAKE_CURRENT_BINARY_DIR}/NuWorld.nacp)
  set(nro ${CMAKE_CURRENT_BINARY_DIR}/NuWorld.nro)
  set(icon ${CMAKE_CURRENT_SOURCE_DIR}/assets/switch/icon.jpg)
  add_custom_command(TARGET ${target} POST_BUILD
    COMMAND ${NW_NACPTOOL} --create "CrashWOC: NuWorld" "denzi-gh, NX port" "${NW_PORT_VERSION}" ${nacp}
    COMMAND ${NW_ELF2NRO} $<TARGET_FILE:${target}> ${nro} --nacp=${nacp} --icon=${icon}
    COMMENT "Packing NuWorld.nro"
    VERBATIM)
endfunction()

# $<LINK_LIBRARY:WHOLE_ARCHIVE,...> (the game library): CMake knows it per platform, not for NintendoSwitch.
foreach(lang C CXX)
  set(CMAKE_${lang}_LINK_LIBRARY_USING_WHOLE_ARCHIVE "LINKER:--whole-archive" "<LINK_ITEM>" "LINKER:--no-whole-archive")
  set(CMAKE_${lang}_LINK_LIBRARY_USING_WHOLE_ARCHIVE_SUPPORTED TRUE)
endforeach()

# No libdl on the Switch (Dear ImGui links ${CMAKE_DL_LIBS}).
set(CMAKE_DL_LIBS "")
