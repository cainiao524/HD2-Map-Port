/* City Stamp Lot (local.city-stamp-lot): makes the lot of the two Illuminate city "Take Down Overship" cannon stamps
 * bigger, for a ported map that is larger than the lot (zz.mirage-city: de_mirage, 150 x 152 m, in a 64 x 64 m lot).
 *
 * A stamp's shape record is in generated_stamp_settings (a DL file the game loads at boot; HellForge cannot patch it):
 * the stamp key, then a header of {pointer, count} pairs. Pair +0x00 is the collision circles, pair +0x10 the
 * rectangles, 0x1C bytes each: {centre x, centre y, half width, half depth, f32 0, f32 1, u32 1}. A city stamp has one
 * rectangle and no circle: c7ce516136b0e10f (-9.90, -0.19, 32, 32), 5a54edf794bde5ed (0.60, -1.10, 32, 32).
 *
 * The mod scans the game's memory for these records once the game has loaded its data, checks each against the
 * values above, and writes the new half sizes (lot.txt in the mod folder: "half 110", default 110, so 220 x 220 m: the map is 150 x 152 m and a point of interest just outside the lot still spreads its own props (trees) about 30 m inward; 78 (156 m, 2026-12-04 test) kept the city buildings out but not those trees).
 * It checks them again every 15 s and scans again if a record moved. Nothing else is changed; on any other build
 * nothing matches and nothing is written.
 *
 * 0.2.0 (2026-12-05): the full scan takes 50-120 s. Two sessions that started the city mission before it ended crashed
 * in the level pass SpawnLevelLayers (one while the scan was running, one 2 s after the lot was written mid-generation);
 * every session that started it after the write played. So the mod first tries a fast lookup for 60 s: in all three
 * sessions that found them, c7ce's rectangle sat 0x3F64 past a 64 KB boundary and 5a54's 0x104B8 after it, so only
 * that spot of each 64 KB is read (milliseconds) and both rectangles must match. The full scan is the fallback.
 *
 * Tested (2026-12-04/05): the city generator clears its own buildings, roads and points of interest over the bigger
 * lot, and the mission still generates. */
#include "hellforge_mod.h"

#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <math.h>

static const HfApi* hf;
static HfMod* g_mod;

typedef struct { uint64_t key; const char* name; float cx, cy, half; uintptr_t rect; int done; } Lot;
static Lot g_lots[] = {
    {0xC7CE516136B0E10Full, "c7ce516136b0e10f", -9.9008f, -0.1874f, 32.0f, 0, 0},
    {0x5A54EDF794BDE5EDull, "5a54edf794bde5ed", 0.6000f, -1.1000f, 32.0f, 0, 0},
};
#define LOTS (sizeof g_lots / sizeof g_lots[0])
static float g_half = 110.0f;

static int ReadProc(uintptr_t a, void* out, size_t n)
{
    SIZE_T got = 0;
    return ReadProcessMemory(GetCurrentProcess(), (LPCVOID)a, out, n, &got) && got == n;
}

static int Near(float a, float b) { return fabsf(a - b) < 0.01f; }

/* The rectangle a record at `at` (the key) points to, if it is this stamp's: 0 otherwise. */
static uintptr_t RectOf(uintptr_t at, const Lot* lot, int patched)
{
    uint64_t ptr = 0, count = 0;
    float r[6];
    if (!ReadProc(at + 8 + 0x10, &ptr, 8) || !ReadProc(at + 8 + 0x18, &count, 8)) return 0;
    if (count != 1 || ptr < 0x10000 || ptr > 0x7FFFFFFFFFFFull) return 0;
    if (!ReadProc((uintptr_t)ptr, r, sizeof r)) return 0;
    if (!Near(r[0], lot->cx) || !Near(r[1], lot->cy) || !Near(r[4], 0.0f) || !Near(r[5], 1.0f)) return 0;
    if (!((Near(r[2], lot->half) && Near(r[3], lot->half)) || (patched && Near(r[2], g_half) && Near(r[3], g_half))))
        return 0;
    return (uintptr_t)ptr;
}

static void Scan(void)
{
    static uint8_t chunk[1 << 20];
    uintptr_t at = 0x10000;
    MEMORY_BASIC_INFORMATION mi;
    while (at < 0x7FFFFFFF0000ull && VirtualQuery((LPCVOID)at, &mi, sizeof mi) == sizeof mi)
    {
        uintptr_t base = (uintptr_t)mi.BaseAddress, end = base + mi.RegionSize;
        DWORD prot = mi.Protect & 0xFF;
        if (mi.State == MEM_COMMIT && mi.Type == MEM_PRIVATE && !(mi.Protect & PAGE_GUARD) &&
            (prot == PAGE_READWRITE || prot == PAGE_READONLY))
            for (uintptr_t p = base; p < end; p += sizeof chunk)
            {
                SIZE_T want = end - p < sizeof chunk ? (SIZE_T)(end - p) : sizeof chunk, got = 0;
                if (p >= (uintptr_t)chunk && p < (uintptr_t)chunk + sizeof chunk) continue;
                if (!ReadProcessMemory(GetCurrentProcess(), (LPCVOID)p, chunk, want, &got) || got < 16) continue;
                for (SIZE_T o = 0; o + 8 <= got; o += 8)
                {
                    uint64_t v;
                    memcpy(&v, chunk + o, 8);
                    for (size_t k = 0; k < LOTS; k++)
                        if (v == g_lots[k].key && !g_lots[k].rect)
                        {
                            uintptr_t r = RectOf(p + o, &g_lots[k], 1);
                            if (r) g_lots[k].rect = r;
                        }
                }
            }
        at = end;
    }
}

#define FAST_OFFSET 0x3F64u   /* c7ce's rectangle past a 64 KB boundary */
#define FAST_PAIR 0x104B8u    /* 5a54's rectangle after c7ce's */
#define FAST_MS 60000u        /* how long after the game's load the fast lookup is tried (then the full scan) */

/* A rectangle of this stamp at `at`: centre, original or patched half size, 0, 1.0, u32 1. */
static int RectIs(uintptr_t at, const Lot* lot)
{
    float r[6];
    uint32_t one = 0;
    if (!ReadProc(at, r, sizeof r) || !ReadProc(at + 0x18, &one, 4)) return 0;
    return one == 1 && Near(r[0], lot->cx) && Near(r[1], lot->cy) && Near(r[4], 0.0f) && Near(r[5], 1.0f) &&
           ((Near(r[2], lot->half) && Near(r[3], lot->half)) || (Near(r[2], g_half) && Near(r[3], g_half)));
}

static void FastFind(void)
{
    uintptr_t at = 0x10000;
    MEMORY_BASIC_INFORMATION mi;
    while (at < 0x7FFFFFFF0000ull && VirtualQuery((LPCVOID)at, &mi, sizeof mi) == sizeof mi)
    {
        uintptr_t base = (uintptr_t)mi.BaseAddress, end = base + mi.RegionSize;
        DWORD prot = mi.Protect & 0xFF;
        if (mi.State == MEM_COMMIT && mi.Type == MEM_PRIVATE && !(mi.Protect & PAGE_GUARD) &&
            (prot == PAGE_READWRITE || prot == PAGE_READONLY))
            for (uintptr_t p = (base + 0xFFFF) & ~(uintptr_t)0xFFFF; p + FAST_OFFSET + 0x1C <= end; p += 0x10000)
                if (RectIs(p + FAST_OFFSET, &g_lots[0]) && RectIs(p + FAST_OFFSET + FAST_PAIR, &g_lots[1]))
                {
                    g_lots[0].rect = p + FAST_OFFSET;
                    g_lots[1].rect = p + FAST_OFFSET + FAST_PAIR;
                    return;
                }
        at = end;
    }
}

static void Patch(Lot* lot)
{
    float h[2] = {g_half, g_half}, now[2];
    if (!ReadProc(lot->rect + 8, now, sizeof now)) { lot->rect = 0; return; }
    if (Near(now[0], g_half) && Near(now[1], g_half)) { lot->done = 1; return; }
    if (!Near(now[0], lot->half) || !Near(now[1], lot->half)) { lot->rect = 0; return; }
    if (hf->write(lot->rect + 8, h, sizeof h) == 0)
    {
        lot->done = 1;
        hf->log(g_mod, "%s: lot rectangle at %#llx: half size %.1f -> %.1f (%.0f x %.0f m)", lot->name,
                (unsigned long long)lot->rect, (double)lot->half, (double)g_half, (double)(2 * g_half), (double)(2 * g_half));
    }
    else hf->log(g_mod, "%s: write at %#llx failed", lot->name, (unsigned long long)lot->rect);
}

static DWORD WINAPI Worker(LPVOID unused)
{
    (void)unused;
    int reported = 0;
    DWORD start = GetTickCount();
    for (int round = 0;; round++)
    {
        int missing = 0;
        for (size_t k = 0; k < LOTS; k++)
        {
            Lot* lot = &g_lots[k];
            if (lot->rect)
            {
                float r[6];
                int ok = ReadProc(lot->rect, r, sizeof r) && Near(r[0], lot->cx) && Near(r[1], lot->cy) &&
                         (Near(r[2], lot->half) || Near(r[2], g_half));
                if (!ok)
                {
                    hf->log(g_mod, "%s: the record at %#llx moved; scanning again", lot->name, (unsigned long long)lot->rect);
                    lot->rect = 0; lot->done = 0;
                }
                else Patch(lot);
            }
            if (!lot->rect) missing++;
        }
        int fast = GetTickCount() - start < FAST_MS;
        if (missing)
        {
            DWORD t0 = GetTickCount();
            if (fast) FastFind(); else Scan();
            int found = 0;
            for (size_t k = 0; k < LOTS; k++) if (g_lots[k].rect) { found++; Patch(&g_lots[k]); }
            if (found || (!fast && (!reported || round % 20 == 0)))
            {
                hf->log(g_mod, "%s %d: %d of %u lot records found (%lu ms, %lu s after load)", fast ? "fast lookup" : "scan",
                        round, found, (unsigned)LOTS, (unsigned long)(GetTickCount() - t0),
                        (unsigned long)((GetTickCount() - start) / 1000));
                if (!fast) reported = 1;
            }
            if (!fast && found)
                hf->log(g_mod, "found by the full scan: a mission started before this line was made with the 64 m lot");
        }
        Sleep(missing ? (fast ? 1000 : 10000) : 15000);
    }
    return 0;
}

static void ReadConfig(void)
{
    char path[MAX_PATH];
    _snprintf_s(path, sizeof path, _TRUNCATE, "%s\\lot.txt", hf->mod_folder(g_mod));
    FILE* f = NULL;
    if (fopen_s(&f, path, "r") == 0 && f)
    {
        float v;
        char line[128];
        while (fgets(line, sizeof line, f))
            if (sscanf_s(line, "half %f", &v) == 1 && v >= 16.0f && v <= 200.0f) g_half = v;
        fclose(f);
    }
    hf->log(g_mod, "lot half size %.1f m (%s)", (double)g_half, path);
}

static void Loaded(HfMod* mod, HfEvent event, void* user)
{
    (void)mod; (void)event; (void)user;
    HANDLE t = CreateThread(NULL, 0, Worker, NULL, 0, NULL);
    if (t) CloseHandle(t);
}

HF_MOD_EXPORT int hellforge_mod_init(const HfApi* api, HfMod* mod)
{
    hf = api;
    g_mod = mod;
    if (strcmp(hf->build_id(), "25480438") != 0)
    {
        hf->log(mod, "game build %s: made for 25480438, nothing done", hf->build_id());
        return 0;
    }
    ReadConfig();
    return hf->on(mod, HF_EVENT_GAME_LOADED, Loaded, NULL);
}
