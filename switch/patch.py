#!/usr/bin/env python3
"""Apply the single-player, cheat and Nintendo Switch overlay to upstream reG2."""
from pathlib import Path
import re
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: patch.py <upstream-reG2-directory>")
root = Path(sys.argv[1]).resolve()


def edit(rel, old, new, count=1):
    path = root / rel
    content = path.read_text(encoding="utf-8")
    found = content.count(old)
    if found < count:
        raise SystemExit(f"{rel}: expected {count} match(es), found {found}: {old[:100]!r}")
    path.write_text(content.replace(old, new, count), encoding="utf-8")


# Add only the port overlay files; all game code remains checked out from reG2-project/reG2.
overlay_files = {
    "net_disabled.cpp": r"""// Single-player-only build: keep inert compatibility methods for legacy call sites.
#include "Source/NetPlay.hpp"
#include "Source/NetUi.hpp"
#include "Source/Game.hpp"
#include "Source/sound_obj.hpp"
#include <stdlib.h>
#include <string.h>

DEFINE_GLOBAL(NetPlay, gNetPlay, 0x7071E8);

NetPlay::NetPlay()
{
    mbModem = 0;
    mModemNum = 0;
    mbIsHost = 0;
    mPlayerIdx = 0;
    mReceiveDisabled = 1;
    mTimeDiff = 0;
    mCount = 0;
    memset(&mN2, 0, sizeof(mN2));
}
NetPlay::~NetPlay() = default;
s32 NetPlay::SetProtoAndConnection(GUID*, Network_Buffer*) { return 0; }
s32 NetPlay::InitializeConnection() { return 0; }
void NetPlay::Disconnect() {}
s32 NetPlay::DeletePlayerFromGroup(u32) { return 0; }
void NetPlay::GetPlayerName(wchar_t* destination, u32)
{
    if (destination) destination[0] = 0;
}
void NetPlay::SetExitGameCallBack(s32, Game*) {}
s32 NetPlay::CountActivePlayers() { return 0; }
bool NetPlay::WaitForPlayersSync() { return false; }
s32 NetPlay::SendToPlayer(Network_Buffer*, s32, char_type) { return 0; }
bool NetPlay::ReceiveGameMessage(Network_Buffer*, s32*, u32*) { return false; }
void NetPlay::SendToAll(Network_Buffer*) {}
s32 NetPlay::SendPlayerIsQuitting() { return 0; }
s32 NetPlay::SendGiveUp(s32) { return 0; }

NetUi::NetUi() = default;
NetUi::~NetUi() = default;
s32 NetUi::ShowNetworkUiBlocking(HINSTANCE) { return 0; }
s32 __stdcall NetUi::cb_FillSessionList(NetUi*, Network_NameList*) { return 0; }
void NetUi::CopyGameSettings(NetworkGameSettings*) {}
char_type* NetUi::GetMapName() { static char_type empty[] = ""; return empty; }
char_type* NetUi::GetMapStyName() { static char_type empty[] = ""; return empty; }
char_type* NetUi::GetMapScrName() { static char_type empty[] = ""; return empty; }

// What the game still calls from the network code (port/net) that this build leaves out.
// SoundPosEntry's allocator was a rollback pool there; the game expects zeroed memory, as calloc gives.
void* SoundPosEntry::operator new(size_t size) { return calloc(1, size); }
void SoundPosEntry::operator delete(void* p) { free(p); }
// The network game's simulation benchmark hook, called at every frame flip.
void SimBench_Frame(unsigned) {}
""",
    "cheats.cpp": r"""#include "settings.hpp"
#include "Weapon.hpp"
#include "Ped.hpp"
#include "Car.hpp"

// Only player-owned weapons are affected; NPC ammunition remains unchanged.
bool port_InfiniteAmmoForWeapon(const Weapon* pWeapon)
{
    if (!pWeapon || !PortSettings::InfiniteAmmo()) return false;
    const bool pedOwnerIsPlayer = pWeapon->mpPed && pWeapon->mpPed->is_player();
    const bool carOwnerIsPlayer = pWeapon->mCar && pWeapon->mCar->mDriver && pWeapon->mCar->mDriver->is_player();
    return pedOwnerIsPlayer || carOwnerIsPlayer;
}
""",
    "switch_setup.cpp": r"""// Switch homebrew setup: the NRO does not bundle copyrighted GTA2 data.
#include "../setup/setup.hpp"
#include <SDL3/SDL.h>
#include <switch.h>
#include <filesystem>
#include <string>
#include <cstdio>

namespace fs = std::filesystem;

void port_SetWindowIcon(SDL_Window*) {}

bool port_PrepareGameFolder(bool, bool, const char*)
{
    // libnx exposes the SD card through devoptab; mount it before using sdmc:/.
    const Result mountResult = fsdevMountSdmc();
    if (R_FAILED(mountResult))
    {
        // Some launch environments may already have mounted sdmc. Accept that
        // only if the expected game data is actually reachable.
        FILE* probe = std::fopen("sdmc:/switch/reG2/data/fstyle.sty", "rb");
        if (probe)
        {
            std::fclose(probe);
        }
        else
        {
            SDL_Log("Cannot mount or access the Switch SD card (libnx result 0x%08X).", mountResult);
            return false;
        }
    }

    const fs::path folder("sdmc:/switch/reG2");
    std::error_code ec;
    fs::current_path(folder, ec);
    if (ec)
    {
        SDL_Log("Cannot enter sdmc:/switch/reG2: %s", ec.message().c_str());
        return false;
    }

    fs::create_directories("player", ec);
    ec.clear();
    fs::create_directories("test", ec);

    ec.clear();
    const bool styleExists = fs::exists("data/fstyle.sty", ec);
    if (!styleExists)
    {
        SDL_Log("GTA2 data is missing. Expected data/fstyle.sty under sdmc:/switch/reG2.");
        return false;
    }

    return true;
}

int port_Prepare(const char*, const char*, std::string* pError)
{
    if (pError) *pError = "The Switch build has no desktop installer. Copy your own GTA2 game-data folders beside reG2.nro.";
    return 1;
}
""",
    "switch_fnmatch.h": r"""// newlib (devkitA64) has no FNM_CASEFOLD. The game only matches simple masks such as *.sty, case-insensitively.
#pragma once
#include <fnmatch.h>
#include <ctype.h>

static inline bool port_fnmatch_ci_impl(const char* p, const char* s)
{
    for (;; ++p, ++s)
    {
        switch (*p)
        {
            case '\0':
                return *s == '\0';
            case '*':
                while (p[1] == '*')
                {
                    ++p;
                }
                for (const char* t = s;; ++t)
                {
                    if (port_fnmatch_ci_impl(p + 1, t))
                    {
                        return true;
                    }
                    if (*t == '\0')
                    {
                        return false;
                    }
                }
            case '?':
                if (*s == '\0')
                {
                    return false;
                }
                break;
            default:
                if (tolower((unsigned char)*p) != tolower((unsigned char)*s))
                {
                    return false;
                }
                break;
        }
    }
}

static inline int port_fnmatch_ci(const char* pattern, const char* name)
{
    return port_fnmatch_ci_impl(pattern, name) ? 0 : 1;
}

// The flags argument (FNM_CASEFOLD) is dropped by the preprocessor, so it need not exist.
#define fnmatch(pattern, name, flags) port_fnmatch_ci((pattern), (name))
""",
    "gcc_shim.h": r"""// devkitA64 is GCC. clang accepts these MSVC keywords under -fms-extensions; GCC does not.
#pragma once
#define __int64 long long
#define __int32 int
#define __int16 short
#define __int8 char
#define __stdcall
#define __cdecl
#define __fastcall
#define __thiscall
#define _stdcall
#define _cdecl
#define _fastcall
#define __declspec(x)
#define __w64
#define __unaligned
#define __forceinline inline
""",
}
for filename, content in overlay_files.items():
    (root / "port" / "src" / filename).write_text(content, encoding="utf-8")

cmake_path = root / "port/CMakeLists.txt"
cmake = cmake_path.read_text(encoding="utf-8")

# Upstream currently enables the ENet stack for every native build. Make it a real build option,
# defaulting OFF for web and Switch. The user ZIP already has the option, so retain it and just
# change its default for Switch.
if "option(GTA2_NET_PLAY" not in cmake:
    edit(
        "port/CMakeLists.txt",
        """if(NOT (WIN32 AND GTA2_PORT_DIRECTX))
    enable_testing()
    include(net/net.cmake)
endif()
if(NOT GTA2_GAME)
    return()
endif()
""",
        """# Desktop builds retain multiplayer; Switch and web builds are single-player by default.
if(EMSCRIPTEN OR CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
    set(GTA2_NET_PLAY_DEFAULT OFF)
else()
    set(GTA2_NET_PLAY_DEFAULT ON)
endif()
option(GTA2_NET_PLAY "Build modern online multiplayer (ENet, client/server and lobby UI)" ${GTA2_NET_PLAY_DEFAULT})
if(NOT (WIN32 AND GTA2_PORT_DIRECTX) AND GTA2_NET_PLAY)
    enable_testing()
    include(net/net.cmake)
endif()
if(NOT GTA2_GAME)
    return()
endif()
""",
    )
else:
    edit(
        "port/CMakeLists.txt",
        """if(EMSCRIPTEN)
    set(GTA2_NET_PLAY_DEFAULT OFF)
else()
    set(GTA2_NET_PLAY_DEFAULT ON)
endif()""",
        """if(EMSCRIPTEN OR CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
    set(GTA2_NET_PLAY_DEFAULT OFF)
else()
    set(GTA2_NET_PLAY_DEFAULT ON)
endif()""",
    )

# The modern network sources are excluded entirely in single-player builds. Keep the shared CRC32
# helper because the game's CD-script parser still uses it.
if "set(gta2_src ${lib_src} ${net_game_src}" in cmake:
    edit(
        "port/CMakeLists.txt",
        """    list(FILTER lib_src EXCLUDE REGEX "/Source/(NetPlay|NetUi)\\\\.cpp$")
    set(gta2_src ${lib_src} ${net_game_src} ${ROOT}/test.cpp ${ROOT}/StdAfx.cpp
        src/debug_stubs.cpp src/menu.cpp""",
        """    list(FILTER lib_src EXCLUDE REGEX "/Source/(NetPlay|NetUi)\\\\.cpp$")
    if(GTA2_NET_PLAY)
        set(network_game_src ${net_game_src})
    else()
        set(network_game_src ${CMAKE_CURRENT_LIST_DIR}/src/net_disabled.cpp ${CMAKE_CURRENT_LIST_DIR}/net/core/crc32.cpp)
    endif()
    set(gta2_src ${lib_src} ${network_game_src} ${ROOT}/test.cpp ${ROOT}/StdAfx.cpp
        src/debug_stubs.cpp src/cheats.cpp src/menu.cpp""",
    )
    edit(
        "port/CMakeLists.txt",
        "src/debug_stubs.cpp src/menu.cpp src/options_menu.cpp",
        "src/debug_stubs.cpp src/cheats.cpp src/menu.cpp src/options_menu.cpp",
    )
    edit(
        "port/CMakeLists.txt",
        """    # A browser has no UDP sockets: no network play on the web.
    if(NOT EMSCRIPTEN)
        target_compile_definitions(gta2 PRIVATE GTA2_NET_PLAY)
    endif()
""",
        """    if(GTA2_NET_PLAY)
        target_compile_definitions(gta2 PRIVATE GTA2_NET_PLAY)
    endif()
""",
    )
    edit(
        "port/CMakeLists.txt",
        """    if(EMSCRIPTEN)
        include(${CMAKE_CURRENT_LIST_DIR}/web/web.cmake)
        target_link_libraries(gta2 PRIVATE enet)
    else()
""",
        """    if(EMSCRIPTEN)
        include(${CMAKE_CURRENT_LIST_DIR}/web/web.cmake)
    else()
""",
    )
    edit(
        "port/CMakeLists.txt",
        "target_link_libraries(gta2 PRIVATE gta2gl ${setup_lib} bink SDL3::SDL3 enet ${CMAKE_DL_LIBS} Threads::Threads)",
        "target_link_libraries(gta2 PRIVATE gta2gl ${setup_lib} bink SDL3::SDL3 ${CMAKE_DL_LIBS} Threads::Threads)",
    )
    edit(
        "port/CMakeLists.txt",
        """    endif()
    if(openal_runtime AND NOT APPLE)
""",
        """    endif()
    if(GTA2_NET_PLAY)
        target_link_libraries(gta2 PRIVATE enet)
    endif()
    if(openal_runtime AND NOT APPLE)
""",
    )
else:
    # The uploaded source snapshot already has the no-network source split; add the cheat helper
    # to both of its native target lists.
    if "src/debug_stubs.cpp src/cheats.cpp src/menu.cpp" not in cmake:
        edit(
            "port/CMakeLists.txt",
            "src/debug_stubs.cpp src/menu.cpp src/options_menu.cpp",
            "src/debug_stubs.cpp src/cheats.cpp src/menu.cpp src/options_menu.cpp",
            count=2,
        )

# Switch cannot run the desktop installer or curl-based update checker.
edit(
    "port/CMakeLists.txt",
    """    if(EMSCRIPTEN)
        set(GTA2_UPDATE_CHECK OFF CACHE BOOL "" FORCE)
    endif()
""",
    """    if(EMSCRIPTEN OR CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
        set(GTA2_UPDATE_CHECK OFF CACHE BOOL "" FORCE)
    endif()
""",
)

# Replace installer/archive extraction with a check for the user's own data folder beside the NRO.
edit(
    "port/CMakeLists.txt",
    """    set(GTA2_SETUP_DEPS_DIR "" CACHE PATH "Install prefix of libarchive and unshield")
    file(GLOB setup_src ${CMAKE_CURRENT_LIST_DIR}/setup/*.cpp)
    if(EMSCRIPTEN)
        # The page imports the game's data with install.cpp alone (web/web.cmake's reg2_import).
        set(setup_src ${CMAKE_CURRENT_LIST_DIR}/setup/install.cpp)
    endif()
    add_library(gta2setup STATIC ${setup_src})
    target_link_libraries(gta2setup PRIVATE SDL3::SDL3)
    if(GTA2_SETUP_DEPS_DIR)
""",
    """    if(CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
        set(setup_src ${CMAKE_CURRENT_LIST_DIR}/src/switch_setup.cpp)
        add_library(gta2setup STATIC ${setup_src})
        target_link_libraries(gta2setup PRIVATE SDL3::SDL3)
    else()
        set(GTA2_SETUP_DEPS_DIR "" CACHE PATH "Install prefix of libarchive and unshield")
        file(GLOB setup_src ${CMAKE_CURRENT_LIST_DIR}/setup/*.cpp)
        if(EMSCRIPTEN)
            # The page imports the game's data with install.cpp alone (web/web.cmake's reg2_import).
            set(setup_src ${CMAKE_CURRENT_LIST_DIR}/setup/install.cpp)
        endif()
        add_library(gta2setup STATIC ${setup_src})
        target_link_libraries(gta2setup PRIVATE SDL3::SDL3)
        if(GTA2_SETUP_DEPS_DIR)
""",
)
edit(
    "port/CMakeLists.txt",
    """    if(NOT WIN32)
        # The C++ library's wchar_t.
        target_compile_options(gta2setup PRIVATE -fno-short-wchar)
    endif()

    # The Bink 1 decoder""",
    """        if(NOT WIN32)
            # The C++ library's wchar_t.
            target_compile_options(gta2setup PRIVATE -fno-short-wchar)
        endif()
    endif()

    # The Bink 1 decoder""",
)

# The generic Unix linker option is not valid for devkitA64's linker.
edit(
    "port/CMakeLists.txt",
    "elseif(NOT EMSCRIPTEN)\n            target_link_options(gta2 PRIVATE ${arch_flags} -Wl,--no-dependent-libraries -Wl,--error-limit=0)",
    "elseif(NOT EMSCRIPTEN AND NOT CMAKE_SYSTEM_NAME STREQUAL \"NintendoSwitch\")\n            target_link_options(gta2 PRIVATE ${arch_flags} -Wl,--no-dependent-libraries -Wl,--error-limit=0)",
)

# ---- GCC (devkitA64) compatibility -------------------------------------------------------------
# Upstream is built with clang only. devkitA64 is GCC 15, so:
# (a) drop the clang-only flags (-fasm-blocks, -fno-autolink) and add -fpermissive/-Wno-narrowing;
# (b) force-include src/gcc_shim.h for the MSVC keywords (__int64, __stdcall, __declspec ...);
# (c) the sources use defined(__clang__) to mean "not VC6"; GCC must take the same branch.
edit(
    "port/CMakeLists.txt",
    """add_compile_options(
    ${arch_flags} -fms-extensions -fasm-blocks -fshort-wchar -fsigned-char
    -fno-strict-aliasing -fwrapv -ftrivial-auto-var-init=zero -fno-delete-null-pointer-checks -fno-autolink ${warning_flags}
    -Wno-address-of-temporary -Wno-c++11-narrowing)""",
    """if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    add_compile_options(
        ${arch_flags} -fms-extensions -fshort-wchar -fsigned-char
        -fno-strict-aliasing -fwrapv -ftrivial-auto-var-init=zero -fno-delete-null-pointer-checks ${warning_flags}
        -Wno-narrowing "$<$<COMPILE_LANGUAGE:CXX>:-fpermissive>")
    set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -include ${CMAKE_CURRENT_LIST_DIR}/src/gcc_shim.h")
else()
    add_compile_options(
        ${arch_flags} -fms-extensions -fasm-blocks -fshort-wchar -fsigned-char
        -fno-strict-aliasing -fwrapv -ftrivial-auto-var-init=zero -fno-delete-null-pointer-checks -fno-autolink ${warning_flags}
        -Wno-address-of-temporary -Wno-c++11-narrowing)
endif()""",
)
for rel in (
    "Source/InputRecorder_67F8B0.cpp", "Source/cl_proxy.cpp", "Source/error.hpp", "Source/input.cpp",
    "Source/Function.hpp", "Source/ExePatcher.cpp", "Source/error.cpp",
):
    path = root / rel
    text = path.read_text(encoding="utf-8")
    if "defined(__clang__)" not in text:
        raise SystemExit(f"{rel}: no defined(__clang__) found; upstream changed, review the GCC patch")
    path.write_text(text.replace("defined(__clang__)", "(defined(__clang__) || defined(__GNUC__))"), encoding="utf-8")

# newlib has no FNM_CASEFOLD: use a small case-insensitive matcher (src/switch_fnmatch.h) in both places.
for rel in ("port/compat/src/crt.cpp", "port/compat/src/kernel_posix.cpp"):
    edit(rel, "#include <fnmatch.h>", '#include "../../src/switch_fnmatch.h"')

# devkitA64 has no libdl, and nothing in this build calls dlopen (only the Android, web and network code does).
edit(
    "port/CMakeLists.txt",
    """        find_package(Threads REQUIRED)
        set(setup_lib gta2setup)""",
    """        if(CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
            set(CMAKE_DL_LIBS "")
        endif()
        find_package(Threads REQUIRED)
        set(setup_lib gta2setup)""",
)

# NACP metadata + NRO conversion. The NRO intentionally contains no copyrighted GTA2 data files.
cmake = cmake_path.read_text(encoding="utf-8")
if "Packaging reG2 as a Nintendo Switch NRO" not in cmake:
    ending = "    endif()\nendif()\n"
    if not cmake.endswith(ending):
        raise SystemExit("port/CMakeLists.txt: unexpected final platform block; cannot add NRO packaging")
    package = """    endif()

    if(CMAKE_SYSTEM_NAME STREQUAL "NintendoSwitch")
        # The renderer declares its GL entry points itself, from the bundled Khronos header (as Android and macOS do).
        target_include_directories(gta2 PRIVATE ${CMAKE_CURRENT_LIST_DIR}/renderer/khronos)
        target_include_directories(gta2gl PRIVATE ${CMAKE_CURRENT_LIST_DIR}/renderer/khronos)
        # Static SDL3's EGL/OpenGL ES backend needs Mesa's libraries, after SDL3 on the link line.
        foreach(lib EGL glapi drm_nouveau)
            find_library(SWITCH_${lib}_LIB ${lib})
            if(SWITCH_${lib}_LIB)
                target_link_libraries(gta2 PRIVATE ${SWITCH_${lib}_LIB})
            else()
                message(WARNING "lib${lib} not found: install the devkitPro package switch-mesa")
            endif()
        endforeach()
        find_program(NACPTOOL nacptool HINTS "$ENV{DEVKITPRO}/tools/bin" REQUIRED)
        find_program(ELF2NRO elf2nro HINTS "$ENV{DEVKITPRO}/tools/bin" REQUIRED)
        set(SWITCH_NACP "${CMAKE_CURRENT_BINARY_DIR}/reg2.nacp")
        set(SWITCH_NRO "${CMAKE_CURRENT_BINARY_DIR}/reG2.nro")
        add_custom_command(OUTPUT "${SWITCH_NRO}"
            COMMAND "${NACPTOOL}" --create "GTA2 reG2" "reG2 community" "1.0.0" "${SWITCH_NACP}"
            COMMAND "${ELF2NRO}" "$<TARGET_FILE:gta2>" "${SWITCH_NRO}"
                "--nacp=${SWITCH_NACP}" "--icon=$ENV{DEVKITPRO}/libnx/default_icon.jpg"
            DEPENDS gta2
            VERBATIM
            COMMENT "Packaging reG2 as a Nintendo Switch NRO")
        add_custom_target(gta2_nro ALL DEPENDS "${SWITCH_NRO}")
    endif()
endif()
"""
    cmake_path.write_text(cmake[:-len(ending)] + package, encoding="utf-8")

# Adapt the entry point: no NetMain, reject legacy -N, and avoid unsupported crash-report APIs on Switch.
main_path = root / "port/compat/src/main.cpp"
main = main_path.read_text(encoding="utf-8")
if "#if defined(GTA2_NET_PLAY)" not in main:
    main = main.replace(
        '#include "../../net/net_main.hpp"',
        '#include <ctype.h>\n#if defined(GTA2_NET_PLAY)\n    #include "../../net/net_main.hpp"\n#endif',
    )
    usage = re.compile(r"(?m)^([ \t]*)NetMain_PrintUsage\(\);$")
    main, n_usage = usage.subn(
        lambda m: m.group(1) + '#if defined(GTA2_NET_PLAY)\n' + m.group(1) + '    NetMain_PrintUsage();\n'
        + m.group(1) + '#else\n' + m.group(1) + '    puts("Usage: reg2 [--setup] [--data <folder>]");\n'
        + m.group(1) + '#endif',
        main,
    )
    if n_usage != 1:
        raise SystemExit(f"port/compat/src/main.cpp: expected one NetMain_PrintUsage call, found {n_usage}")
    server_flag = re.compile(r'(?m)^([ \t]*)gPortServer \|= !strcmp\(argv\[i\], "--server"\);$')
    main, n_server = server_flag.subn(
        lambda m: m.group(1) + '#if defined(GTA2_NET_PLAY)\n' + m.group(1)
        + '    gPortServer |= !strcmp(argv[i], "--server");\n' + m.group(1) + '#endif',
        main,
    )
    if n_server != 1:
        raise SystemExit(f"port/compat/src/main.cpp: expected one --server flag, found {n_server}")
    net_block = '''    const int net = NetMain_Init(args); // --server, --connect (port/docs/netcode.md)
    if (net < 0)
    {
        port_LogExit(1);
        return 1;
    }
    if (net > 0)
    {
        args.push_back("-N"); // the game's switch for a network game
    }'''
    if net_block not in main:
        raise SystemExit("port/compat/src/main.cpp: could not locate NetMain_Init block")
    disabled_block = '''#if defined(GTA2_NET_PLAY)
''' + net_block + '''
#else
    // Prevent the decompiled game from entering its legacy multiplayer code path.
    for (const std::string& arg : args)
    {
        std::string lower = arg;
        for (char& c : lower) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
        const bool legacy = lower.size() == 2 && (lower[0] == '-' || lower[0] == '/') && lower[1] == 'n';
        if (legacy || lower == "--server" || lower == "--connect")
        {
            fprintf(stderr, "reg2: multiplayer is disabled in this build\\n");
            port_LogExit(1);
            return 1;
        }
    }
#endif'''
    main = main.replace(net_block, disabled_block, 1)

main = main.replace(
    '#if !defined(_WIN32) && !defined(__EMSCRIPTEN__) && !defined(__ANDROID__)',
    '#if !defined(_WIN32) && !defined(__EMSCRIPTEN__) && !defined(__ANDROID__) && !defined(__SWITCH__)',
)
main = main.replace(
    '#elif defined(__EMSCRIPTEN__) || defined(__ANDROID__)',
    '#elif defined(__EMSCRIPTEN__) || defined(__ANDROID__) || defined(__SWITCH__)',
)
main_path.write_text(main, encoding="utf-8")

# The real Button() implementation uses the cache; patch its exact body instead if
# this upstream revision has the cached implementation.
pad_path = root / "port/compat/src/pad.cpp"
pad = pad_path.read_text(encoding="utf-8")
old_button = """bool Button(SDL_GamepadButton b)
{
    if (!sPadCache || b < 0 || b >= SDL_GAMEPAD_BUTTON_COUNT)
    {
        return ReadButton(b);
    }
    const Uint32 bit = 1u << b;"""
new_button = """bool Button(SDL_GamepadButton b)
{
#if defined(__SWITCH__)
    // Use Nintendo Switch face-button positions as the game's A/B/X/Y actions:
    // Switch A=right, B=bottom, X=top, Y=left. SDL names these positions
    // EAST, SOUTH, NORTH and WEST respectively.
    if (b == SDL_GAMEPAD_BUTTON_SOUTH)
        b = SDL_GAMEPAD_BUTTON_EAST; // game A -> physical Switch A
    else if (b == SDL_GAMEPAD_BUTTON_EAST)
        b = SDL_GAMEPAD_BUTTON_SOUTH; // game B -> physical Switch B
    else if (b == SDL_GAMEPAD_BUTTON_WEST)
        b = SDL_GAMEPAD_BUTTON_NORTH; // game X -> physical Switch X
    else if (b == SDL_GAMEPAD_BUTTON_NORTH)
        b = SDL_GAMEPAD_BUTTON_WEST;  // game Y -> physical Switch Y
#endif
    if (!sPadCache || b < 0 || b >= SDL_GAMEPAD_BUTTON_COUNT)
    {
        return ReadButton(b);
    }
    const Uint32 bit = 1u << b;"""
if old_button not in pad:
    raise SystemExit("pad.cpp: could not find cached Button() implementation")
pad_path.write_text(pad.replace(old_button, new_button, 1), encoding="utf-8")

# The touch overlay creates virtual SDL gamepad buttons directly, so give its
# semantic A/B/X/Y actions the same Nintendo Switch physical positions.
touch_path = root / "port/src/touch_controls.cpp"
touch = touch_path.read_text(encoding="utf-8")
old_touch_faces = """const u32 kA = 1u << SDL_GAMEPAD_BUTTON_SOUTH, kB = 1u << SDL_GAMEPAD_BUTTON_EAST, kX = 1u << SDL_GAMEPAD_BUTTON_WEST,
          kY = 1u << SDL_GAMEPAD_BUTTON_NORTH, kStart = 1u << SDL_GAMEPAD_BUTTON_START,"""
new_touch_faces = """#if defined(__SWITCH__)
// Nintendo Switch: A=right, B=bottom, X=top, Y=left.
const u32 kA = 1u << SDL_GAMEPAD_BUTTON_EAST, kB = 1u << SDL_GAMEPAD_BUTTON_SOUTH,
          kX = 1u << SDL_GAMEPAD_BUTTON_NORTH, kY = 1u << SDL_GAMEPAD_BUTTON_WEST;
#else
const u32 kA = 1u << SDL_GAMEPAD_BUTTON_SOUTH, kB = 1u << SDL_GAMEPAD_BUTTON_EAST,
          kX = 1u << SDL_GAMEPAD_BUTTON_WEST, kY = 1u << SDL_GAMEPAD_BUTTON_NORTH;
#endif
const u32 kStart = 1u << SDL_GAMEPAD_BUTTON_START,"""
if old_touch_faces not in touch:
    raise SystemExit("touch_controls.cpp: face-button constants not found")
touch = touch.replace(old_touch_faces, new_touch_faces, 1)
touch_path.write_text(touch, encoding="utf-8")

# The prompt atlas chooses a letter for each semantic game action. Ask SDL for
# the button at the corresponding Switch position, rather than the Xbox order.
prompts_path = root / "port/src/prompts.cpp"
prompts = prompts_path.read_text(encoding="utf-8")
old_prompt_faces = """    static const SDL_GamepadButton kFaces[4] = {SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_WEST,
                                                SDL_GAMEPAD_BUTTON_NORTH};"""
new_prompt_faces = """#if defined(__SWITCH__)
    {
        // The picture's letter is the one printed on the Switch button that triggers the action. The game reads
        // these SDL buttons for its A, B, X and Y (Button() in compat/src/pad.cpp); the pad's own binding says
        // which of the Switch's buttons that is (libnx numbers them A, B, X, Y as 0 to 3).
        static const SDL_GamepadButton kRead[4] = {SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_SOUTH,
                                                   SDL_GAMEPAD_BUTTON_NORTH, SDL_GAMEPAD_BUTTON_WEST};
        s32 letter = glyph; // A, B, X, Y in turn when the binding is not known
        int count = 0;
        SDL_GamepadBinding** pBindings = pPad ? SDL_GetGamepadBindings(pPad, &count) : nullptr;
        for (int i = 0; pBindings && i < count; i++)
        {
            const SDL_GamepadBinding& binding = *pBindings[i];
            if (binding.output_type == SDL_GAMEPAD_BINDTYPE_BUTTON && binding.output.button == kRead[glyph] &&
                binding.input_type == SDL_GAMEPAD_BINDTYPE_BUTTON && binding.input.button >= 0 && binding.input.button < 4)
            {
                letter = binding.input.button;
                break;
            }
        }
        SDL_free(pBindings);
        return kXboxCells + letter;
    }
#endif
    static const SDL_GamepadButton kFaces[4] = {SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_WEST,
                                                SDL_GAMEPAD_BUTTON_NORTH};"""
if old_prompt_faces not in prompts:
    raise SystemExit("prompts.cpp: face-button prompt mapping not found")
prompts = prompts.replace(old_prompt_faces, new_prompt_faces, 1)
prompts_path.write_text(prompts, encoding="utf-8")

# Switch: no style question. The Enhanced GAMEPLAY settings (day/night cycle, twin stick, autosave, ...) are applied
# once on first run; the renderer enhancements stay off (see ApplyStyle below), as they crash Switch's driver.
edit(
    "port/src/welcome.cpp",
    """    const char* pAgain = SDL_getenv("GTA2_WELCOME");
    return (pAgain && atoi(pAgain)) || !gRegistry.Get_Screen_Setting("port_style_chosen", 0);""",
    """#if defined(__SWITCH__)
    if (!gRegistry.Get_Screen_Setting("port_switch_defaults", 0))
    {
        PortSettings::ApplyStyle(PortSettings::kEnhancedStyle);
        gRegistry.Set_Screen_Setting("port_switch_defaults", 1);
        gRegistry.Set_Screen_Setting("port_style_chosen", 1);
    }
    return false;
#else
    const char* pAgain = SDL_getenv("GTA2_WELCOME");
    return (pAgain && atoi(pAgain)) || !gRegistry.Get_Screen_Setting("port_style_chosen", 0);
#endif""",
)

# Switch: the style choice and the menu's GRAPHICS preset never touch the renderer enhancements.
edit(
    "port/src/settings.cpp",
    """    for (s32 i = 0; i < kNumPresetValues; i++)
    {
        SetStyleSetting(kPresetValues[i].mId, PresetTarget(kPresetValues[i], enhanced ? kEnhanced : kClassic));
    }
    gRegistry.Set_Screen_Setting("gl_preset", enhanced ? kEnhanced : kClassic);
    ApplyRenderOptions();""",
    """#if defined(__SWITCH__)
    // The renderer enhancements (per pixel lighting, bloom, shadows, AA, effects) stay at CLASSIC on Switch.
    gRegistry.Set_Screen_Setting("gl_preset", kClassic);
#else
    for (s32 i = 0; i < kNumPresetValues; i++)
    {
        SetStyleSetting(kPresetValues[i].mId, PresetTarget(kPresetValues[i], enhanced ? kEnhanced : kClassic));
    }
    gRegistry.Set_Screen_Setting("gl_preset", enhanced ? kEnhanced : kClassic);
#endif
    ApplyRenderOptions();""",
)
edit(
    "port/src/settings.cpp",
    """            const s32 preset = current == kCustom ? (delta < 0 ? kClassic : kEnhanced) : (current == kClassic ? kEnhanced : kClassic);
            for (s32 i = 0; i < kNumPresetValues; i++)""",
    """            const s32 preset = current == kCustom ? (delta < 0 ? kClassic : kEnhanced) : (current == kClassic ? kEnhanced : kClassic);
#if defined(__SWITCH__)
            break; // Switch: the graphics preset is fixed at CLASSIC
#endif
            for (s32 i = 0; i < kNumPresetValues; i++)""",
)

# Avoid depending on uname() in Horizon OS.
edit(
    "port/compat/src/log.cpp",
    "#include <fcntl.h>\n#include <sys/utsname.h>\n#include <unistd.h>",
    "#include <fcntl.h>\n#if !defined(__SWITCH__)\n#include <sys/utsname.h>\n#endif\n#include <unistd.h>",
)
edit(
    "port/compat/src/log.cpp",
    """#else
    struct utsname u;
    return uname(&u) == 0 ? std::string(u.sysname) + " " + u.release + " " + u.machine : "?";
#endif
}""",
    """#elif defined(__SWITCH__)
    return "Nintendo Switch";
#else
    struct utsname u;
    return uname(&u) == 0 ? std::string(u.sysname) + " " + u.release + " " + u.machine : "?";
#endif
}""",
)

# Persistent cheats in the existing pause-menu Game settings page.
edit("port/src/settings.hpp", "    kInfiniteLives,\n    kAmbientOcclusion,", "    kInfiniteLives,\n    kInfiniteHealth,\n    kInfiniteAmmo,\n    kAmbientOcclusion,")
edit("port/src/settings.hpp", "    kDifficultyGroup,\n    kTimeOfDayGroup,", "    kDifficultyGroup,\n    kCheatsGroup,\n    kTimeOfDayGroup,")
edit(
    "port/src/settings.hpp",
    "bool InfiniteLives();\n// The flag from the setting or the registry's debug setting, from the latter alone for an attract demo.\nvoid ApplyInfiniteLives(bool demo);",
    "bool InfiniteLives();\nbool InfiniteHealth();\nbool InfiniteAmmo();\n// The flag from the setting or the registry's debug setting, from the latter alone for an attract demo.\nvoid ApplyInfiniteLives(bool demo);",
)
edit(
    "port/src/settings.cpp",
    "kDifficultyGroup, kRetry, kKfRespawn, kInfiniteLives,\n                            kTimeOfDayGroup",
    "kDifficultyGroup, kRetry, kKfRespawn, kInfiniteLives,\n                            kCheatsGroup, kInfiniteHealth, kInfiniteAmmo,\n                            kTimeOfDayGroup",
)
edit(
    "port/src/settings.cpp",
    'L"FRENZY RESPAWN", L"INFINITE LIVES", L"AMBIENT OCCLUSION"',
    'L"FRENZY RESPAWN", L"INFINITE LIVES", L"INFINITE HEALTH", L"INFINITE AMMO", L"AMBIENT OCCLUSION"',
)
edit(
    "port/src/settings.cpp",
    'const wchar_t* const kGroupNames[kGroupsEnd - kCount - 1] = {L"SAVES", L"DIFFICULTY", L"TIME OF DAY",',
    'const wchar_t* const kGroupNames[kGroupsEnd - kCount - 1] = {L"SAVES", L"DIFFICULTY", L"CHEATS", L"TIME OF DAY",',
)
edit(
    "port/src/settings.cpp",
    '        case kInfiniteLives:\n            return "port_infinite_lives";\n        case kAmbientOcclusion:',
    '        case kInfiniteLives:\n            return "port_infinite_lives";\n        case kInfiniteHealth:\n            return "port_infinite_health";\n        case kInfiniteAmmo:\n            return "port_infinite_ammo";\n        case kAmbientOcclusion:',
)
edit(
    "port/src/settings.cpp",
    'bool InfiniteLives()\n{\n    return Screen(kInfiniteLives) != 0;\n}\n\nvoid ApplyInfiniteLives',
    'bool InfiniteLives()\n{\n    return Screen(kInfiniteLives) != 0;\n}\n\nbool InfiniteHealth()\n{\n    return !IsNetworkGame() && Screen(kInfiniteHealth) != 0;\n}\n\nbool InfiniteAmmo()\n{\n    return !IsNetworkGame() && Screen(kInfiniteAmmo) != 0;\n}\n\nvoid ApplyInfiniteLives',
)
edit(
    "port/src/settings.cpp",
    '        case kInfiniteLives:\n            return L"YOU NEVER RUN OUT OF LIVES: NO GAME OVER";\n        default:',
    '        case kInfiniteLives:\n            return L"YOU NEVER RUN OUT OF LIVES: NO GAME OVER";\n        case kInfiniteHealth:\n            return L"YOUR PLAYER NEVER TAKES DAMAGE";\n        case kInfiniteAmmo:\n            return L"YOUR WEAPONS NEVER USE AMMUNITION";\n        default:',
)
edit(
    "port/src/settings.cpp",
    '        case kInfiniteLives:\n            gRegistry.Set_Screen_Setting(ScreenName(id), Screen(id) ? 0 : 1);\n            // In a game at once; a network game keeps its cleared debug flags, a replay those it was recorded with.\n            if (port_GameRunning() && !IsNetworkGame() && !PortSaves::Replaying())\n            {\n                ApplyInfiniteLives(false);\n            }\n            break;',
    '        case kInfiniteLives:\n            gRegistry.Set_Screen_Setting(ScreenName(id), Screen(id) ? 0 : 1);\n            // In a game at once; a network game keeps its cleared debug flags, a replay those it was recorded with.\n            if (port_GameRunning() && !IsNetworkGame() && !PortSaves::Replaying())\n            {\n                ApplyInfiniteLives(false);\n            }\n            break;\n        case kInfiniteHealth:\n        case kInfiniteAmmo:\n            gRegistry.Set_Screen_Setting(ScreenName(id), Screen(id) ? 0 : 1);\n            break;',
)

edit(
    "Source/Ped.cpp",
    '#include "../port/src/rumble.hpp"\n#include "../port/src/net_hooks.hpp" // the network game\'s hooks (port/docs/netcode.md)',
    '#include "../port/src/rumble.hpp"\n#include "../port/src/settings.hpp"\n#include "../port/src/net_hooks.hpp" // the network game\'s hooks (port/docs/netcode.md)',
)
edit(
    "Source/Ped.cpp",
    "    // Port: a network client's players lose health by the server's snapshots only\n    if (gPortProtectsPlayers && mPlayer)\n    {\n        return;\n    }",
    "    // Port: protect the player from network snapshots or the single-player infinite-health cheat.\n    if ((gPortProtectsPlayers && mPlayer) || (mPlayer && PortSettings::InfiniteHealth()))\n    {\n        return;\n    }",
)

edit(
    "Source/Ped.cpp",
    "void Ped::Kill()\n{\n#if defined(GTA2_PORT)\n    // Port: a network client's peds on foot die by the server's death only (port/net/engine/players.cpp)",
    "void Ped::Kill()\n{\n#if defined(GTA2_PORT)\n    if (mPlayer && PortSettings::InfiniteHealth())\n    {\n        return;\n    }\n    // Port: a network client's peds on foot die by the server's death only (port/net/engine/players.cpp)",
)
edit(
    "Source/Weapon.cpp",
    "if (mpPed->PedTypeIs(ped_type::player_2) && !is_infinite_ammo())",
    "if (mpPed->PedTypeIs(ped_type::player_2) && !is_infinite_ammo() && !port_InfiniteAmmoForWeapon(this))",
)

edit(
    "Source/Weapon.hpp",
    "class Weapon\n{",
    "#if defined(GTA2_PORT)\nclass Weapon;\nbool port_InfiniteAmmoForWeapon(const Weapon* pWeapon);\n#endif\n\nclass Weapon\n{",
)
edit(
    "Source/Weapon.hpp",
    "    u8 get_ammo_clips() const\n    {\n        if (is_infinite_ammo())",
    "    u8 get_ammo_clips() const\n    {\n#if defined(GTA2_PORT)\n        if (port_InfiniteAmmoForWeapon(this))\n        {\n            return -1;\n        }\n#endif\n        if (is_infinite_ammo())",
)
edit(
    "Source/Weapon.hpp",
    "    inline bool HasAmmo() const\n    {\n        return mAmmo != 0;\n    }",
    "    inline bool HasAmmo() const\n    {\n#if defined(GTA2_PORT)\n        return mAmmo != 0 || port_InfiniteAmmoForWeapon(this);\n#else\n        return mAmmo != 0;\n#endif\n    }",
)
edit(
    "Source/Weapon.hpp",
    "    __forceinline void decrement_ammo()\n    {\n        s32 new_ammo = mAmmo - 10;",
    "    __forceinline void decrement_ammo()\n    {\n#if defined(GTA2_PORT)\n        if (port_InfiniteAmmoForWeapon(this))\n        {\n            return;\n        }\n#endif\n        s32 new_ammo = mAmmo - 10;",
)
edit(
    "Source/Weapon.hpp",
    "    void DecreaseAmmo()\n    {\n        if (!is_infinite_ammo())",
    "    void DecreaseAmmo()\n    {\n#if defined(GTA2_PORT)\n        if (port_InfiniteAmmoForWeapon(this))\n        {\n            return;\n        }\n#endif\n        if (!is_infinite_ammo())",
)

# Switch is a console display, not a resizable desktop window. Start it fullscreen and
# derive the game resolution from the actual SDL pixel surface (handheld or docked).
edit(
    "port/compat/src/window.cpp",
    "#elif defined(__ANDROID__)\n    const SDL_WindowFlags density = SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_FULLSCREEN;\n#else\n    const SDL_WindowFlags density = 0;",
    "#elif defined(__ANDROID__)\n    const SDL_WindowFlags density = SDL_WINDOW_HIGH_PIXEL_DENSITY | SDL_WINDOW_FULLSCREEN;\n#elif defined(__SWITCH__)\n    const SDL_WindowFlags density = SDL_WINDOW_FULLSCREEN;\n#else\n    const SDL_WindowFlags density = 0;",
)
edit(
    "port/compat/src/video_port.cpp",
    "#if defined(__EMSCRIPTEN__) || defined(__ANDROID__)\n    // The page's canvas (or the Android window) is the screen, full screen or not; the browser's screen size says nothing about it.",
    "#if defined(__EMSCRIPTEN__) || defined(__ANDROID__) || defined(__SWITCH__)\n    // The page canvas, Android window, or Switch display is the screen; use its actual pixel dimensions.",
)

# Saves: the game writes "file.tmp" and renames it over the real save. On Switch the SD card's rename() fails when the
# destination already exists, so the first save of a slot worked and every later one failed. Move the old file aside,
# put the new one in, then drop the old one (and put it back if that fails).
edit(
    "port/src/saves.cpp",
    "#include <fcntl.h>\n#include <limits.h>",
    "#include <errno.h>\n#include <fcntl.h>\n#include <limits.h>",
)
edit(
    "port/src/saves.cpp",
    "    return rename(from, to) == 0;\n#endif\n}",
    """#if defined(__SWITCH__)
    if (rename(from, to) == 0)
    {
        return true;
    }
    const int firstError = errno;
    char old[PATH_MAX];
    snprintf(old, sizeof(old), "%s.old", to);
    unlink(old);
    if (rename(to, old) == 0)
    {
        if (rename(from, to) == 0)
        {
            unlink(old);
            return true;
        }
        rename(old, to);
    }
    SDL_Log("Save: could not move %s to %s (errno %d: %s)", from, to, firstError, strerror(firstError));
    return false;
#else
    return rename(from, to) == 0;
#endif
#endif
}""",
)

# Set to True for a build that writes every game log line (including save errors) to sdmc:/switch/reG2/reG2.log.
# Normally the game only writes that file for a crash or an error box.
SWITCH_GAME_LOG = True
if SWITCH_GAME_LOG:
    edit(
        "port/compat/src/log.cpp",
        """    if (const char* pEnvPath = getenv("GTA2_LOG_FILE"))
    {
        CreateLog(pEnvPath);
    }
#endif
    sWriteTried""",
        """#if defined(__SWITCH__)
    CreateLog("sdmc:/switch/reG2/reG2.log");
#else
    if (const char* pEnvPath = getenv("GTA2_LOG_FILE"))
    {
        CreateLog(pEnvPath);
    }
#endif
#endif
    sWriteTried""",
    )
    # Append instead of starting the file over on every launch, so a crash's log survives the next start.
    edit(
        "port/compat/src/log.cpp",
        "    return open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);",
        "#if defined(__SWITCH__)\n    return open(path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);\n#else\n    return open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);\n#endif",
    )

if SWITCH_GAME_LOG:
    # Trace the save step by step, so the last line in reG2.log names the call that was running when it died.
    SV = "port/src/saves.cpp"
    edit(SV, "#if defined(GTA2_PORT_SDL)\n#include <SDL3/SDL_log.h>\n#endif\n\nnamespace PortSaves",
         "#if defined(GTA2_PORT_SDL)\n#include <SDL3/SDL_log.h>\n#endif\n#if defined(__SWITCH__) && defined(GTA2_PORT_SDL)\n"
         "#define SAVE_TRACE(...) SDL_Log(__VA_ARGS__)\n#else\n#define SAVE_TRACE(...) ((void)0)\n#endif\n\nnamespace PortSaves")
    edit(SV, "    port_resolve_path(pTo, to);\n    const int fd = open(from, O_RDONLY);",
         "    port_resolve_path(pTo, to);\n    SAVE_TRACE(\"Save: move %s -> %s\", from, to);\n    const int fd = open(from, O_RDONLY);")
    edit(SV, "#if defined(__SWITCH__)\n    if (rename(from, to) == 0)\n    {\n        return true;\n    }\n    const int firstError = errno;",
         "#if defined(__SWITCH__)\n    SAVE_TRACE(\"Save: synced, renaming\");\n    if (rename(from, to) == 0)\n    {\n        SAVE_TRACE(\"Save: renamed\");\n        return true;\n    }\n"
         "    const int firstError = errno;\n    SAVE_TRACE(\"Save: rename failed (errno %d), moving the old file aside\", firstError);")
    edit(SV, "    if (rename(to, old) == 0)\n    {\n        if (rename(from, to) == 0)\n        {\n            unlink(old);\n            return true;\n        }\n        rename(old, to);",
         "    if (rename(to, old) == 0)\n    {\n        SAVE_TRACE(\"Save: old file aside\");\n        if (rename(from, to) == 0)\n        {\n            unlink(old);\n            SAVE_TRACE(\"Save: replaced\");\n            return true;\n        }\n"
         "        SAVE_TRACE(\"Save: new file did not go in, putting the old one back\");\n        rename(old, to);")
    edit(SV, "    FILE* pFile = fopen(temp, \"wb\");\n    bool ok = pFile != NULL;\n    for (s32 i = 0; i < count && ok; i++)",
         "    FILE* pFile = fopen(temp, \"wb\");\n    bool ok = pFile != NULL;\n    SAVE_TRACE(\"Save: temp file %s\", pFile ? \"opened\" : \"not opened\");\n    for (s32 i = 0; i < count && ok; i++)")
    edit(SV, "    ok = pFile && fclose(pFile) == 0 && ok;\n    sWritten = ok && Commit(temp, pFileName);",
         "    SAVE_TRACE(\"Save: parts written (%d), closing\", (int)ok);\n    ok = pFile && fclose(pFile) == 0 && ok;\n    SAVE_TRACE(\"Save: closed (%d), committing\", (int)ok);\n    sWritten = ok && Commit(temp, pFileName);\n    SAVE_TRACE(\"Save: commit done (%d)\", (int)sWritten);")
    edit(SV, "    const bool backedUp = sWriting == kWritingAutosave && Move(pFileName, backup);\n    const bool ok = Move(pTempName, pFileName);",
         "    const bool backedUp = sWriting == kWritingAutosave && Move(pFileName, backup);\n    SAVE_TRACE(\"Save: backup step done (%d)\", (int)backedUp);\n    const bool ok = Move(pTempName, pFileName);")
    edit(SV, "    gScriptManager->SaveGame(name);\n    sWriting = kWritingChurchSave;\n    sAutosaveAtSpot = false;\n    return sWritten;",
         "    SAVE_TRACE(\"Save: SaveGame starting for %s\", name);\n    gScriptManager->SaveGame(name);\n    SAVE_TRACE(\"Save: SaveGame returned (%d)\", (int)sWritten);\n    sWriting = kWritingChurchSave;\n    sAutosaveAtSpot = false;\n    return sWritten;")
    edit("port/src/autosave.cpp", "    return PortSaves::Autosave(pSpot);\n}",
         "    const bool saved = PortSaves::Autosave(pSpot);\n#if defined(GTA2_PORT_SDL)\n    SDL_Log(\"Autosave: %s\", saved ? \"saved\" : \"not saved\");\n#endif\n    return saved;\n}")

print(f"Applied the reG2 single-player/Switch overlay to {root}")
