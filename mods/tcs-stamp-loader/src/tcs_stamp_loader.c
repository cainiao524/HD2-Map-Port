/* TCS Stamp Loader (local.tcs-stamp-loader): the Deactivate TCS stamp (mission #92) as a map-port carrier.
 *
 * Extracted from the Dark Fluid & TCS port (local.darkfluid-port 1.3.2), keeping only what the Deactivate TCS stamp
 * needs to be generated in a mission, plus the read-only generation measurements used to size ported maps. The Dark
 * Fluid mission (#93), its drill / vessel / payload logic and the research dumps are left out.
 *
 * What it does, all at run time in memory (no game file is changed):
 *   - registers the two removed TCS stamps (TCS-A 465af3d39ab42964, TCS-B 004f0e2fc6bcdb32) as location items, copies
 *     of the Launch ICBM stamp's item with every difficulty level allowed (level word 0xFFFE) and the 2024 / 1.001.104
 *     registration fields (PlaceItems);
 *   - gives each its own shape record: the collision circles the generator flattens and keeps clear. By default the 2024
 *     circles; with tcs_area.txt in the mod folder ("circle x y r" per line, stamp metres, up to 64, r < 400) those
 *     circles instead, for ported maps bigger than the 2024 site (MakeShape, LoadTcsArea);
 *   - checks, on every GenerateMissionStampList pass, that the stamp settings patch gave the stamps their objective
 *     entries (InsertObjectiveEntries; the entries themselves come from the map pack's settings patch);
 *   - keeps the bundles the stamp levels draw on resident (Tick);
 *   - opens the two TCS objectives at the mission start, as the game's OnLanded event would (OpenTcsObjectives);
 *   - guards three crashes seen with these stamps (objective unit walk, script data of dead handles, world id free/stop)
 *     and a NULL entity string in the generator;
 *   - logs generation passes, restarts, the TCS lot's measured radii and placement ("tcs area active", "tcs measure",
 *     "tcs radii", "tcs retry", "tcs positions").
 *
 * The stamp levels, their objective records and the map itself come from a map pack (a patch of the boot bundle and the
 * stamp levels); this mod carries no game data. Game build 25480438 only: on any other build it does nothing. Addresses
 * from HellForge's native/mod-loader/difficulty.c and MDBE 0.4.7 game.h for that build, and the port's own analysis. */
#include "hellforge_mod.h"
#include "hellforge_functions.h"
#include "hellforge_globals.h"

#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <math.h>

#define BUILD "25480438"
#define RVA_MISSIONS 0x3773420u
#define MISSION_ROWS 162u
#define MISSION_ROW 0x380u
#define LOCATION_ITEM 0x1C8u

static const HfApi* hf;
static HfMod* g_mod;
static uintptr_t g_game;

/* Reference stamps that exist in this build: their entries and items are the templates. */
static const struct { uint64_t key; const char* name; } kStamps[] = {
    {0xAE345C87AC24630Full, "reference: gen_prime_prospecting_drill_01"},
    {0x413C46C846CA6482ull, "reference: gen_prime_launch_icbm_01"},
};
enum { K_DRILL1, K_ICBM1 };

static int Rd(uintptr_t address, void* out, size_t size) { return address != 0 && hf->read(address, out, size) == 0; }

/* game.dll is loaded after the mod's init; find it once the game has its data. */
static int FindGame(void)
{
    size_t size = 0;
    if (g_game) return 1;
    g_game = hf->module_base("game.dll", &size);
    if (g_game == 0 || size < RVA_MISSIONS + MISSION_ROWS * MISSION_ROW)
    {
        hf->log(g_mod, "game.dll is not loaded as expected (base %#llx, size %#llx)", (unsigned long long)g_game, (unsigned long long)size);
        g_game = 0;
        return 0;
    }
    hf->log(g_mod, "game.dll at %#llx", (unsigned long long)g_game);
    return 1;
}

/* How the generator picks an objective's stamp (game.dll 0xF8E530, GenerateMissionStampList): for each objective id it
 * takes the id's type index (its place in the 158-entry table at game.dll+0x2150030; Launch ICBM 49), then walks every
 * item of every location group and keeps the items whose stamp key has an entry in the stamp/objective hash map
 * ([pass+0x38]: +0x18 buckets of 0x40 bytes, +0x20 their count, +0x48 the empty key; an entry is 32 type-index bytes,
 * the key at +0x20, record indices and counts from +0x28) listing that type index. A stamp therefore needs an objective
 * entry (from the map pack's settings patch) and a location item (placed here). */
#define OBJ_ICBM 0xB469DB1Cu
#define OBJ_TCS_DEACTIVATE 0x0A7BF185u
#define RVA_OBJ_TYPES 0x2150030u
#define OBJ_TYPES 158u

/* The TCS stamps with their 2024 collision circles (the 2024-06-01 game's StampHashMap). The records-only stamp has no
 * level or package in the 2024 build either, so it gets no location item; it is listed for the entry check. */
typedef struct { float x, y, r; } Circle;
static const Circle kTcsA[] = {{-113.9332f, 1.6879f, 62.2630f}, {27.5262f, -113.5004f, 52.4549f}, {9.7274f, 7.6619f, 74.4026f}, {0.7000f, 105.1000f, 54.4481f}, {-59.7384f, 98.7591f, 57.5169f}, {26.8485f, -46.6481f, 49.8012f}, {-62.0314f, 32.3382f, 26.4729f}, {-56.4968f, -47.6235f, 37.4953f}, {-0.3002f, -105.8282f, 68.6005f}, {60.1000f, 93.1000f, 60.0821f}};
static const Circle kTcsB[] = {{-76.5000f, -141.3000f, 42.2855f}, {20.2000f, -49.7000f, 85.9336f}, {78.8000f, 73.8000f, 73.4286f}, {-144.2000f, -87.9000f, 76.5637f}, {0.2000f, -150.2000f, 39.4567f}, {-34.8000f, 69.4000f, 73.4286f}, {-58.8000f, -32.0000f, 104.0849f}, {24.3000f, 94.8000f, 49.9920f}};
static const Circle kTcsRecords[] = {{-57.6185f, 86.3509f, 63.7596f}, {65.7721f, 88.6916f, 51.2959f}, {-1.4556f, 53.1444f, 77.1017f}, {22.8237f, -76.7208f, 65.7766f}, {-25.3763f, -80.9484f, 61.8066f}, {-162.8501f, 37.8839f, 32.4843f}};
static const struct { uint64_t key; const char* name; const Circle* circles; uint32_t count; } kPorted[] = {
    {0x465AF3D39AB42964ull, "Deactivate TCS site A (271dd)", kTcsA, 10},
    {0x004F0E2FC6BCDB32ull, "Deactivate TCS site B (e3319)", kTcsB, 8},
    {0xA04D0A191031ACADull, "Deactivate TCS, records only (a04d0a19)", kTcsRecords, 6}};
#define PORTED_COUNT (sizeof kPorted / sizeof kPorted[0])

/* 1.3.1: tcs_area.txt in the mod folder, one "circle x y r" per line (stamp coordinates, metres): when it is there,
 * both TCS sites get these collision circles (the ground the stamp flattens and keeps clear) instead of their 2024
 * ones (kTcsA, kTcsB: fully flat only about 140 m across). For maps ported into the TCS stamp that are bigger than that
 * (de_dust2: 180 x 211 m, its mission platform south of it down to y -192). No file: the 2024 circles. */
static Circle g_tcsArea[64];
static int g_tcsAreaN = -1;
/* 1.3.2: diagnostic bounds only. Comments from make_tcs_area.py do not change the shape. */
static float g_tcsAreaExtent[4], g_tcsLots[2][4];
static int g_tcsLotCount;
static char g_tcsAreaLabel[96] = "legacy/no source comment";

static void LoadTcsArea(void)
{
    if (g_tcsAreaN >= 0) return;
    g_tcsAreaN = 0;
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\tcs_area.txt", hf->mod_folder(g_mod));
    FILE* f = fopen(path, "r");
    if (!f) { hf->log(g_mod, "tcs area: no %s, the TCS sites keep their 2024 circles", path); return; }
    char line[256];
    while (fgets(line, sizeof line, f) && g_tcsAreaN < (int)(sizeof g_tcsArea / sizeof g_tcsArea[0]))
    {
        float x, y, r;
        float bounds[4];
        if (sscanf(line, " # tcs source: %95s", g_tcsAreaLabel) == 1) continue;
        if ((sscanf(line, " # tcs lot: %f %f %f %f", &bounds[0], &bounds[1], &bounds[2], &bounds[3]) == 4 ||
             sscanf(line, " # tcs platform: %f %f %f %f", &bounds[0], &bounds[1], &bounds[2], &bounds[3]) == 4) &&
            g_tcsLotCount < 2 && isfinite(bounds[0]) && isfinite(bounds[1]) && isfinite(bounds[2]) && isfinite(bounds[3]) &&
            bounds[0] < bounds[2] && bounds[1] < bounds[3])
        {
            memcpy(g_tcsLots[g_tcsLotCount++], bounds, sizeof bounds);
            continue;
        }
        if (sscanf(line, " circle %f %f %f", &x, &y, &r) == 3 && isfinite(x) && isfinite(y) && isfinite(r) && r > 0.0f && r < 400.0f)
        {
            g_tcsArea[g_tcsAreaN].x = x; g_tcsArea[g_tcsAreaN].y = y; g_tcsArea[g_tcsAreaN].r = r;
            g_tcsAreaN++;
        }
    }
    fclose(f);
    hf->log(g_mod, "tcs area: %d circles from %s", g_tcsAreaN, path);
    if (g_tcsAreaN > 0)
    {
        g_tcsAreaExtent[0] = g_tcsArea[0].x - g_tcsArea[0].r;
        g_tcsAreaExtent[1] = g_tcsArea[0].y - g_tcsArea[0].r;
        g_tcsAreaExtent[2] = g_tcsArea[0].x + g_tcsArea[0].r;
        g_tcsAreaExtent[3] = g_tcsArea[0].y + g_tcsArea[0].r;
        for (int index = 1; index < g_tcsAreaN; index++)
        {
            const Circle* circle = &g_tcsArea[index];
            g_tcsAreaExtent[0] = fminf(g_tcsAreaExtent[0], circle->x - circle->r);
            g_tcsAreaExtent[1] = fminf(g_tcsAreaExtent[1], circle->y - circle->r);
            g_tcsAreaExtent[2] = fmaxf(g_tcsAreaExtent[2], circle->x + circle->r);
            g_tcsAreaExtent[3] = fmaxf(g_tcsAreaExtent[3], circle->y + circle->r);
        }
        hf->log(g_mod, "tcs area active: file=tcs_area.txt source=%s circles=%d extent xmin/ymin/xmax/ymax=(%.3f,%.3f,%.3f,%.3f) declared_rects=%d",
                g_tcsAreaLabel, g_tcsAreaN, (double)g_tcsAreaExtent[0], (double)g_tcsAreaExtent[1],
                (double)g_tcsAreaExtent[2], (double)g_tcsAreaExtent[3], g_tcsLotCount);
    }
}


typedef struct { uint32_t set, id, n; uintptr_t at; uint64_t list; } Group;
static Group g_groups[1024];
static uint32_t g_groupCount;

static void ReadGroups(uint64_t holder)
{
    uint64_t sets = 0;
    uint32_t count = 0;
    g_groupCount = 0;
    if (!Rd((uintptr_t)holder + 0x38, &sets, 8) || !Rd((uintptr_t)holder + 0xBC, &count, 4) || !sets || !count || count > 256) return;
    for (uint32_t s = 0; s < count; s++)
    {
        uint64_t set = 0, groups = 0;
        uint32_t setId = 0, n = 0;
        if (!Rd((uintptr_t)sets + 8 * (uintptr_t)s, &set, 8) || !Rd((uintptr_t)set, &setId, 4) || !Rd((uintptr_t)set + 0x28, &groups, 8) ||
            !Rd((uintptr_t)set + 0x30, &n, 4) || !groups || n > 256) continue;
        for (uint32_t g = 0; g < n && g_groupCount < sizeof g_groups / sizeof g_groups[0]; g++)
        {
            Group* e = &g_groups[g_groupCount];
            e->set = setId;
            e->at = (uintptr_t)groups + 0x18 * (uintptr_t)g;
            if (!Rd(e->at, &e->id, 4) || !Rd(e->at + 8, &e->list, 8) || !Rd(e->at + 0x10, &e->n, 4) || e->n > 4096) continue;
            g_groupCount++;
        }
    }
}

/* The group holding an item with this stamp key (and the item), or NULL. */
static Group* FindItem(uint64_t key, uint8_t* item)
{
    for (uint32_t g = 0; g < g_groupCount; g++)
        for (uint32_t i = 0; i < g_groups[g].n && g_groups[g].list; i++)
        {
            uint8_t buf[LOCATION_ITEM];
            uint64_t k;
            if (!Rd((uintptr_t)g_groups[g].list + (uintptr_t)i * LOCATION_ITEM, buf, sizeof buf)) continue;
            memcpy(&k, buf + 8, 8);
            if (k != key) continue;
            if (item) memcpy(item, buf, sizeof buf);
            return &g_groups[g];
        }
    return NULL;
}

static int TypeIndex(uint32_t objective)
{
    for (uint32_t i = 1; i < OBJ_TYPES; i++)
    {
        uint32_t v = 0;
        if (Rd(g_game + RVA_OBJ_TYPES + 4 * i, &v, 4) && v == objective) return (int)i;
    }
    return -1;
}

/* ---- the stamp/objective hash map ---- */
static uint64_t g_omBuckets, g_omEmpty;
static uint32_t g_omCount;

/* The entry holding key, or 0; *slot receives the first free bucket from key % count on (0 if none).
 * Read live (0.5.0): the container's empty marker (+0x48) is ~0, but free buckets hold key 0, and the game's entries sit
 * at (2 * key) % count, not key % count. GenerateMissionStampList probes from key % count and stops only at the key or
 * the marker, so it walks on through free buckets until it meets the key: an entry in any free bucket is found, the
 * first one after key % count soonest. So this walks the whole table the same way. */
static uintptr_t OmFind(uint64_t key, uintptr_t* slot)
{
    if (slot) *slot = 0;
    if (!g_omBuckets || !g_omCount) return 0;
    for (uint32_t p = 0, i = (uint32_t)(key % g_omCount); p < g_omCount; p++, i = (i + 1 == g_omCount) ? 0 : i + 1)
    {
        uintptr_t e = (uintptr_t)g_omBuckets + 0x40 * (uintptr_t)i;
        uint64_t k = *(volatile const uint64_t*)(e + 0x20); /* the game's own heap, in this process */
        if (k == key) return e;
        if (slot && !*slot && (k == 0 || k == g_omEmpty)) *slot = e;
    }
    return 0;
}

static int OmLists(uintptr_t entry, int index)
{
    uint8_t list[32];
    if (!entry || index < 0 || !Rd(entry, list, sizeof list)) return 0;
    for (int b = 0; b < 32; b++) if (list[b] == index) return 1;
    return 0;
}

/* ---- the generator hook ----
 * The stamp/objective map GenerateMissionStampList reads is the pass context's ([pass + 0x38], read at 0xF8E567). A
 * hook on GenerateMissionStampList (0xF8E530) places the location items on its first pass and checks the map just before
 * the game reads it. The stamps' packages are not registered: their dependency bundles are requested and held for the
 * session instead (Tick). */
#define RVA_GEN_STAMP_LIST 0xF8E530u
#define GEN_STAMP_LIST_BYTES "48 89 54 24 10 48 89 4C 24 08 56 41 54 41 56 48 81 EC 00 01 00 00"
typedef void (*GenStampListFn)(void* rcx, void* rdx, void* pass);
static GenStampListFn g_genOriginal;
static volatile LONG g_genCalls;
/* The current game's bundles holding what the ported stamp levels draw on and the game still has (rocks, hive props,
 * markers, the units' materials...), covered greedily from the build's bundle index. Found for the Dark Fluid port's
 * four stamp levels (two Dark Fluid sites, TCS-A, TCS-B); kept whole, since the TCS levels share resources with the
 * first group. The ported resources themselves are in the map pack's patch of the boot bundle and load at start. A
 * package id is a bundle name in this engine: requesting the 2024 package ids made it open bundles that do not exist. */
static const uint64_t kDepBundles[] = {
    0x08E7B8B93E0DC696ull, 0x6B461D0AFD99A5E0ull, 0xC42E3747EFFBFB33ull, 0xD87885C7EAACE597ull,
    0xDA5AEDA5F9638F67ull, 0xDE8ECCC7AA419FC2ull, 0x4FE8DAED70460F7Dull, 0x0DC8FCABDB02111Dull,
    0x3752BFA96CAD0109ull, 0x6FA8FB795E82246Dull, 0xF35C71C092CB956Dull, 0xF6EA02942C173DA0ull,
    0xA97433C287126414ull, 0xB2580B3085C35E37ull, 0xB07E45F469CD5847ull, 0x90A7565630084517ull,
    0xEB620E7A413BDD5Cull, 0x7F4696055D63DCE0ull, 0x7ED1F941859987B4ull, 0xDC179F3D17D27B3Cull,
    0x039FB224D76CCAB4ull, 0x8A895F6DE63C7FC0ull, 0x560C9DE4C61805F2ull, 0x8749FDA0474D5495ull,
    0xF3F9846F08C98455ull, 0x3B2C86DD5B316EB2ull, 0xD357DFDFCDAA6979ull,
    /* 1.0.18: the two Deactivate TCS stamps (271dd, e3319) list 57 shared resources the 27 above do not hold */
    0x326E442AF1EDB7E7ull, 0x09985DC611A3A8B6ull, 0xAD32BB3D8D5896A7ull, 0x3005A4657350D9BBull,
    0xC12CC19227AF98B1ull, 0x7C990F23CF9B9888ull, 0xB17F35B4C464700Aull, 0x76BCD055A5C94034ull,
    0x2B3D269958E2603Dull,
    /* 1.0.21: the full chain (level -> unit -> material -> texture, and the units' physics, animation...) of all four
     * stamp levels, not only the stamp packages' own lists: 240 more resources in 4 bundles (9ba626afa44a3aa3, the boot
     * bundle, is loaded anyway). Without them the TCS stamps drew magenta models (1.0.20 test). */
    0x715DCC69BF13ACB0ull, 0x18235E0C9EC0E636ull, 0xF6FB08CC02D24255ull, 0x3C5227A93C2382A1ull,
};
#define DEP_COUNT (sizeof kDepBundles / sizeof kDepBundles[0])
static int g_itemsPlaced, g_hookTried, g_pkgState[DEP_COUNT], g_pkgRequested, g_pkgWaitLogged, g_pkgResidentLogged = -1;

/* The location-group holder of the level this pass generates: pass+0x18 = lg, [lg+0x2D0] = holder. */
static uint64_t HolderOf(uintptr_t pass)
{
    uint64_t lg = 0, holder = 0;
    if (!pass || !Rd(pass + 0x18, &lg, 8) || !lg || !Rd((uintptr_t)lg + 0x2D0, &holder, 8)) return 0;
    return holder;
}
static void PlaceItems(uintptr_t pass, uint64_t templateKey);

/* Inserts the ported stamps' entries into the stamp/objective map of this generation pass. */
static void InsertObjectiveEntries(uintptr_t pass)
{
    LONG call = InterlockedIncrement(&g_genCalls);
    uint64_t c = 0;
    if (!pass || !Rd(pass + 0x38, &c, 8) || !c || !Rd((uintptr_t)c + 0x18, &g_omBuckets, 8) || !Rd((uintptr_t)c + 0x20, &g_omCount, 4) ||
        !Rd((uintptr_t)c + 0x48, &g_omEmpty, 8) || !g_omBuckets || !g_omCount || g_omCount > (1u << 24))
    {
        if (call <= 3) hf->log(g_mod, "gen %ld: no stamp/objective map at pass %#llx (container %#llx): nothing inserted", call,
                               (unsigned long long)pass, (unsigned long long)c);
        return;
    }
    uintptr_t drillEntry = OmFind(kStamps[K_DRILL1].key, NULL), icbmEntry = OmFind(kStamps[K_ICBM1].key, NULL);
    int idxIcbm = TypeIndex(OBJ_ICBM);
    if (!drillEntry || !OmLists(icbmEntry, idxIcbm))
    {
        if (call <= 3) hf->log(g_mod, "gen %ld: map %#llx (%u buckets, empty key %016llx) lacks the drill (%#llx) or the ICBM under type %d (%#llx): "
                               "nothing inserted", call, (unsigned long long)g_omBuckets, g_omCount, (unsigned long long)g_omEmpty,
                               (unsigned long long)drillEntry, idxIcbm, (unsigned long long)icbmEntry);
        return;
    }
    /* The template is the Launch ICBM stamp (gen_prime_launch_icbm_01): its location item gives the new items' class,
     * shape layout and group. (The TCS+ station's stamp, flags 0x101 centred at 0,0, was tried first: with it the
     * generator's SpreadLocations failed on every map.) */
    ReadGroups(HolderOf(pass));
    if (!FindItem(kStamps[K_ICBM1].key, NULL))
    {
        if (call <= 3) hf->log(g_mod, "gen %ld: the ICBM stamp has no location item: nothing inserted", call);
        return;
    }
    uint64_t tplKey = *(volatile const uint64_t*)(icbmEntry + 0x20);
    if (!g_itemsPlaced) PlaceItems(pass, tplKey);
    uint32_t had = 0;
    for (size_t p = 0; p < PORTED_COUNT; p++)
    {
        uint64_t key = kPorted[p].key;
        uintptr_t have = OmFind(key, NULL);
        if (have)
        {
            had++;
            if (call <= 3)
            {
                uint8_t types[4] = {0};
                uint32_t r[6] = {0};
                Rd(have, types, 4); Rd(have + 0x28, r, sizeof r);
                hf->log(g_mod, "gen %ld: %s: from the settings patch: types %u %u, records %u+%u, names %u+%u", call, kPorted[p].name,
                        types[0], types[1], r[0], r[1], r[4], r[5]);
            }
            continue;
        }
        /* The entries come with the stamps' own 2024 records from the map pack's settings patch (the boot bundle's
         * 9ba626afa44a3aa3.patch_0). Without it nothing is made up: the stamp is simply never chosen. */
        if (call <= 3) hf->log(g_mod, "gen %ld: %s is not in the stamp settings: the settings patch is not loaded", call, kPorted[p].name);
    }
    if (call <= 3)
        hf->log(g_mod, "gen %ld: stamp/objective map %#llx (%u buckets): %u of %u TCS entries there; location items %s", call,
                (unsigned long long)g_omBuckets, g_omCount, had, (unsigned)PORTED_COUNT, g_itemsPlaced == 1 ? "placed" : "NOT placed");
}

/* After the game's pass: what it chose. rcx: [rcx+0x18] the mission stamp list (0x10 each: set, group, item, objective
 * id), [rcx+0x20] the objective list S (+4 ids, +0xD4 count; stamp starts/counts at S-0x78/S-0xF0 with HellForge's
 * 30-objective layout, S+0x54/S+0x94 without); pass+8 the level's radii. Logged for the first 12 passes. */
static void LogStampChoice(uintptr_t rcx, uintptr_t pass, LONG call)
{
    if (call > 12 && call % 25) return;
    uint64_t list = 0, s = 0, radii = 0;
    uint32_t n = 0;
    if (!Rd(rcx + 0x18, &list, 8) || !Rd(rcx + 0x20, &s, 8) || !s || !Rd((uintptr_t)s + 0xD4, &n, 4) || n > 30) return;
    float r[8] = {0};
    if (Rd(pass + 8, &radii, 8) && radii) Rd((uintptr_t)radii, r, sizeof r);
    hf->log(g_mod, "gen %ld result: %u objective(s); radii %.1f %.1f %.1f %.1f %.1f %.1f %.1f %.1f", call, n, (double)r[0], (double)r[1],
            (double)r[2], (double)r[3], (double)r[4], (double)r[5], (double)r[6], (double)r[7]);
    uint32_t total = 0;
    for (uint32_t i = 0; i < n; i++)
    {
        uint32_t id = 0, sa = 0, ca = 0, sb = 0, cb = 0;
        Rd((uintptr_t)s + 4 + 4 * i, &id, 4);
        Rd((uintptr_t)s - 0x78 + 4 * i, &sa, 4); Rd((uintptr_t)s - 0xF0 + 4 * i, &ca, 4);
        Rd((uintptr_t)s + 0x54 + 4 * i, &sb, 4); Rd((uintptr_t)s + 0x94 + 4 * i, &cb, 4);
        const char* name = id == OBJ_TCS_DEACTIVATE ? " DEACTIVATE TERMICIDE TOWER" : "";
        hf->log(g_mod, "    objective %u id %08x%s: stamps start/count %u/%u (30-layout) or %u/%u (game layout)", i, id, name, sa, ca, sb, cb);
        if (ca < 1024 && sa + ca > total) total = sa + ca;
    }
    for (uint32_t k = 0; k < total && k < 48 && list; k++)
    {
        uint32_t e[4] = {0};
        if (!Rd((uintptr_t)list + 16 * (uintptr_t)k, e, sizeof e)) break;
        uint64_t key = 0;
        /* the item's stamp key, from set e[0] / group e[1] / item e[2] is not resolvable here; ids only */
        (void)key;
        hf->log(g_mod, "    stamp %u: set %u group %u item %u objective %08x", k, e[0], e[1], e[2], e[3]);
    }
}

/* ---- 0.8.6: which generator pass sends the level back to the start ----
 * The pass dispatcher (game.dll+0xC14950: rcx the pass list, 0x19B0 per pass with its op at +0; r8 the index; r9d
 * the count) runs one pass per call. The ops of the last passes before GenerateMissionStampList runs again are the
 * pass that failed; logged at each restart (first 30, then every 25th). Op names: 0x8B SpreadLocations, 0x7D the
 * pocket opener, 0xA4 the route rebuild, 0x16 GenerateObjectiveLocations, 0x15 GenerateMissionStampList. */
#define RVA_PASS_DISPATCH 0xC14950u
#define PASS_DISPATCH_BYTES "40 55 53 56 57 41 54 41 56 41 57"
typedef uint64_t (*DispatchFn)(void* rcx, void* rdx, uint32_t* idx, uint32_t count, uint64_t a5, uint64_t a6);
static DispatchFn g_dispOriginal;
static volatile LONG g_opPos, g_opsThisGen;
static int32_t g_opRing[256];

static uint64_t DispatchDetour(void* rcx, void* rdx, uint32_t* idx, uint32_t count, uint64_t a5, uint64_t a6)
{
    uint32_t i = 0;
    int32_t op = -1;
    if (idx && Rd((uintptr_t)idx, &i, 4)) Rd((uintptr_t)rcx + (uintptr_t)i * 0x19B0u, &op, 4);
    LONG at = InterlockedIncrement(&g_opPos);
    g_opRing[at % 256] = op;
    InterlockedIncrement(&g_opsThisGen);
    return g_dispOriginal(rcx, rdx, idx, count, a5, a6);
}

static void LogRestart(LONG gen)
{
    /* 0.8.7: the whole run since the last restart (the new generation's first 7 ops are at the end) */
    if (!g_dispOriginal || gen < 2 || (gen > 6 && gen % 50)) { g_opsThisGen = 0; return; }
    LONG at = g_opPos, n = g_opsThisGen > 250 ? 250 : g_opsThisGen;
    char line[1024] = {0};
    int w = 0;
    for (LONG k = n - 1; k >= 0 && w < (int)sizeof line - 4; k--) w += snprintf(line + w, sizeof line - w, " %02x", (unsigned)g_opRing[(at - k + 256 * 64) % 256] & 0xFF);
    hf->log(g_mod, "restart before gen %ld: %ld passes since the last one:%s", gen, (long)g_opsThisGen, line);
    g_opsThisGen = 0;
}

/* 0.8.8: the generator restart itself. game.dll+0xF25E30 sets the pass index (+0x19B004) back to 0 and clears
 * +0x19B0F0; nothing calls it directly. Its callers' return addresses say which code restarts the level. */
#define RVA_GEN_RESET 0xF25E30u
#define GEN_RESET_BYTES "C7 81 04 B0 19 00 00 00 00 00"
typedef void (*ResetFn)(void* gen);
static ResetFn g_resetOriginal;
static volatile LONG g_resets;

static void ResetDetour(void* gen)
{
    uintptr_t ret = (uintptr_t)__builtin_return_address(0);
    LONG n = InterlockedIncrement(&g_resets);
    if (n <= 8 || n % 50 == 0)
    {
        uint32_t idx = 0;
        int32_t op = -1;
        Rd((uintptr_t)gen + 0x19B004, &idx, 4);
        if (idx) Rd((uintptr_t)gen + (uintptr_t)(idx - 1) * 0x19B0u, &op, 4);
        hf->log(g_mod, "generator reset #%ld from game.dll+%#llx (return address); pass index was %u, the pass before it op %02x; last dispatched op %02x",
                n, (unsigned long long)(ret - g_game), idx, (unsigned)op & 0xFF, (unsigned)g_opRing[g_opPos % 256] & 0xFF);
    }
    g_resetOriginal(gen);
}

/* 0.8.9: the generator's restart request. game.dll+0xF285B0 (rcx the failing pass's entry: op at +0, its name at
 * +0x1988; rdx the pass context, +0x18 the level) counts the restart at lg+0xF954, keeps the first failing pass at
 * lg+0xF958 and sets the abort flag (+0x19B0EA), after which the whole level is generated again. Not called directly:
 * through a pointer. The return address names the code that gave up. */
#define RVA_GEN_RESTART 0xF285B0u
#define GEN_RESTART_BYTES "4C 8B 42 18 41 FF 80 54 F9 00 00"
typedef void (*RestartFn)(void* entry, void* ctx);
static RestartFn g_restartOriginal;
static volatile LONG g_restarts;

static void RestartDetour(void* entry, void* ctx)
{
    uintptr_t ret = (uintptr_t)__builtin_return_address(0);
    LONG n = InterlockedIncrement(&g_restarts);
    if (n <= 12 || n % 50 == 0)
    {
        int32_t op = -1;
        uint64_t nameRef = 0;
        char name[64] = {0};
        Rd((uintptr_t)entry, &op, 4);
        Rd((uintptr_t)entry + 0x1988, &nameRef, 8);
        if (nameRef > 0x10000 && nameRef < 0x7FFFFFFFFFFFull) { Rd((uintptr_t)nameRef, name, sizeof name - 1); }
        for (int k = 0; k < 63 && name[k]; k++) if (name[k] < 32 || name[k] > 126) { name[k] = 0; break; }
        hf->log(g_mod, "generator RESTART #%ld requested by op %02x (name ref %016llx '%s') from game.dll+%#llx; ops run this generation %ld",
                n, (unsigned)op & 0xFF, (unsigned long long)nameRef, name, (unsigned long long)(ret - g_game), (long)g_opsThisGen);
    }
    /* 1.3.2: include failures from passes AFTER SpreadLocations, without the old sampling limit.
     * Verified at F285B0: +F954 u32 count, +F958 first-pass name pointer (not another count). */
    uint64_t level = 0, generator = 0, firstFailure = 0;
    uint32_t retryBefore = 0, retryAfter = 0, readable = 0;
    uint8_t failedBefore = 255, failedAfter = 255;
    if (g_tcsAreaN > 0 && ctx)
    {
        if (Rd((uintptr_t)ctx + 0x18, &level, 8) && level && Rd((uintptr_t)level + 0xF954, &retryBefore, 4)) readable |= 1;
        if (Rd((uintptr_t)ctx + 0x58, &generator, 8) && generator && Rd((uintptr_t)generator + 0x19B0EA, &failedBefore, 1)) readable |= 2;
    }
    g_restartOriginal(entry, ctx);
    if (g_tcsAreaN > 0)
    {
        if (level && Rd((uintptr_t)level + 0xF954, &retryAfter, 4)) readable |= 4;
        if (level && Rd((uintptr_t)level + 0xF958, &firstFailure, 8)) readable |= 8;
        if (generator && Rd((uintptr_t)generator + 0x19B0EA, &failedAfter, 1)) readable |= 16;
        hf->log(g_mod, "tcs retry gen=%ld request=%ld level=%#llx retry=%u->%u failed=%u->%u first_failure_ptr=%#llx read_mask=%#x (generation NOT accepted)",
                g_genCalls, n, (unsigned long long)level, retryBefore, retryAfter, failedBefore, failedAfter,
                (unsigned long long)firstFailure, readable);
    }
}

/* 1.0.4: the D9 crash. The objective setup walks the level tree (game.dll 0x5D2BB0 -> 0x5D2CE0, which recurses into
 * each unit's children) and registers each unit's objective nodes in 0x5D22B0(manager, objective index, unit, filters,
 * kind). 0x5D22B0 looks the unit up in the stamp settings' S2 table (manager+8 -> +0x2CC8 buckets of 0x38, key at +0x20
 * = EngineApi+0x168 [+0x50](unit), S0 start/count at +0x28/+0x2C, records of 0x44 at +0x2C60, u16 node index at +0),
 * asks the engine for each node's handle (EngineApi+0x168 [+0](unit, index)), keeps a handle that passes the filters
 * (EngineApi+0x18 [+0x730](handle, filter) for the 8 filters of 0x18 bytes, or for kind 3/4 the [[[EngineApi+0xB8]]]
 * test), and hands it to EngineApi+0x18 [+0x750](handle). At D9 that call ends in helldivers2.exe+0x32F6CE, reading the
 * NULL that helldivers2.exe+0x9D8C0 returns for the handle (a guess: +0x750 passes the handle on to 0x32F6A0). 1.0.2 tested
 * the objective index instead of the handle (0x5D22B0 indexes objectives with it: [manager+0x60] + index * 0x1078), so
 * it dropped every unit of objective 0 and their children at D1 and still let the D9 one through. This detour repeats
 * 0x5D22B0's lookups and skips only a unit one of whose kept handles has no object; the rest, and the recursion, is the
 * game's own. */
#define RVA_OBJ_UNITS 0x5D22B0u
#define OBJ_UNITS_BYTES "4C 89 44 24 18 53 55 56 57 41 55 48 83 EC 40"
/* 1.0.11: the guard sits on the walk itself (0x5D2CE0: the unit's own nodes via 0x5D22B0, then each child through
 * EngineApi+0x168 [+0x18] / [+0x20], recursing). */
#define RVA_OBJ_WALK 0x5D2CE0u
#define OBJ_WALK_BYTES "48 89 5C 24 08 48 89 6C 24 10 48 89 74 24 18 48 89 7C 24 20 41 54 41 56"
#define RVA_ENGINE_API 0x3326308u
typedef void (*ObjUnitFn)(void* a, uint32_t b, void* unit, void* d, uint32_t e);
static ObjUnitFn g_objUnitOriginal;
static volatile LONG g_unitsChecked;

static int g_resOffset; /* defined with the WorldSpawnUnit hook below */
static uint64_t g_unitRing[8];
static volatile LONG g_unitRingPos;

/* 1.0.5: the D9/D10/D11 landing crash is survived. 1.0.4's look-ahead never fired (the crash is not on a handle
 * without an object), so the detour now records the CPU state (RtlCaptureContext) before it hands a unit to the game;
 * when helldivers2.exe+0x32F6CE then reads its NULL on that thread, the handler puts the CPU back at that point and
 * the detour skips that unit's objective nodes (its children are still walked by the game). Only this one address,
 * only inside the detour's own call. */
/* 1.0.9: per thread. Units are set up on more than one thread: with one shared state another thread's call cleared
 * the armed mark (and overwrote the saved CPU state), so 1.0.7's D9 crash came "outside the guard". Each thread now
 * has its own block (TLS slot, page-aligned for the CONTEXT). */
/* 1.0.11: the walk recurses, so each thread keeps a stack of saved states, one per level. The D9 crash is
 * helldivers2.exe+0x9D8C0 (unit handle -> unit, checked against the handle's generation) returning NULL for a unit the
 * walk still lists but the difficulty took out, and an engine call (EngineApi+0x168 [+0x50] is helldivers2.exe+0x32F6A0)
 * using it unchecked; the crash can come from the unit's own nodes or from its child walk, so the whole level is
 * guarded: on an access violation in the game's code while a level is armed, that level returns (the unit and its
 * children are skipped) and the walk goes on. */
#define GUARD_DEPTH 48
typedef struct { CONTEXT ctx[GUARD_DEPTH]; volatile LONG depth, hit[GUARD_DEPTH]; } Guard;
static DWORD g_guardTls = TLS_OUT_OF_INDEXES;
static Guard* ThreadGuard(void)
{
    if (g_guardTls == TLS_OUT_OF_INDEXES) return NULL;
    Guard* g = (Guard*)TlsGetValue(g_guardTls);
    if (!g)
    {
        g = (Guard*)VirtualAlloc(NULL, sizeof(Guard), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (g) TlsSetValue(g_guardTls, g);
    }
    return g;
}
static uint64_t g_lastUnitKey; /* the S2 key of the unit last looked at (EngineApi+0x168 [+0x50]) */
static volatile LONG g_guardSaves;
static volatile uintptr_t g_guardRip;

/* Names the code around a crash the mod does not handle: the return addresses on the stack that fall in game.dll or
 * helldivers2.exe, and 64 bytes at the faulting instruction, for offline disassembly. */
static void LogCrashSite(EXCEPTION_POINTERS* ep, const char* what)
{
    HMODULE exe = GetModuleHandleA(NULL);
    uintptr_t rip = (uintptr_t)ep->ExceptionRecord->ExceptionAddress, e = (uintptr_t)exe;
    CONTEXT* c = ep->ContextRecord;
    hf->log(g_mod, "%s: rip exe+%#llx, reading %#llx; rax %llx rbx %llx rcx %llx rdx %llx rsi %llx rdi %llx r8 %llx r9 %llx r12 %llx r13 %llx r14 %llx r15 %llx",
            what, (unsigned long long)(rip - e), (unsigned long long)ep->ExceptionRecord->ExceptionInformation[1],
            (unsigned long long)c->Rax, (unsigned long long)c->Rbx, (unsigned long long)c->Rcx, (unsigned long long)c->Rdx, (unsigned long long)c->Rsi,
            (unsigned long long)c->Rdi, (unsigned long long)c->R8, (unsigned long long)c->R9, (unsigned long long)c->R12, (unsigned long long)c->R13,
            (unsigned long long)c->R14, (unsigned long long)c->R15);
    uint8_t code[64] = {0};
    char hx[64 * 2 + 1] = {0};
    if (Rd(rip - 32, code, sizeof code)) { for (int k = 0; k < 64; k++) sprintf(hx + 2 * k, "%02x", code[k]); hf->log(g_mod, "%s: code at rip-32: %s", what, hx); }
    char line[1024];
    size_t at = 0;
    int found = 0;
    for (int k = 0; k < 512 && found < 24; k++)
    {
        uint64_t v = 0;
        if (!Rd((uintptr_t)c->Rsp + 8u * k, &v, 8)) break;
        const char* mod = NULL;
        uintptr_t off = 0;
        if (v > e && v < e + 0x4000000u) { mod = "exe"; off = v - e; }
        else if (g_game && v > g_game && v < g_game + 0x4000000u) { mod = "game"; off = v - g_game; }
        if (!mod) continue;
        found++;
        at += (size_t)snprintf(line + at, sizeof line - at, " %s+%#llx", mod, (unsigned long long)off);
        if (at > sizeof line - 40) break;
    }
    hf->log(g_mod, "%s: stack:%s", what, found ? line : " nothing in exe or game.dll");
}

static LONG WINAPI CrashNamer(EXCEPTION_POINTERS* ep)
{
    static volatile LONG once, other;
    HMODULE exe = GetModuleHandleA(NULL);
    uintptr_t rip = (uintptr_t)ep->ExceptionRecord->ExceptionAddress;
    if (ep->ExceptionRecord->ExceptionCode != EXCEPTION_ACCESS_VIOLATION) return EXCEPTION_CONTINUE_SEARCH;
    int inGame = (rip > (uintptr_t)exe && rip < (uintptr_t)exe + 0x4000000u) || (g_game && rip > g_game && rip < g_game + 0x4000000u);
    Guard* tg = (inGame && g_guardTls != TLS_OUT_OF_INDEXES) ? (Guard*)TlsGetValue(g_guardTls) : NULL;
    if (tg && tg->depth > 0 && tg->depth <= GUARD_DEPTH)
    {
        LONG at = tg->depth - 1;
        g_guardRip = rip;
        tg->hit[at] = 1;
        tg->depth = at;
        memcpy(ep->ContextRecord, &tg->ctx[at], sizeof tg->ctx[at]);
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (rip == (uintptr_t)exe + 0x32F6CEu && InterlockedExchange(&once, 1) == 0)
    {
        LONG at = g_unitRingPos;
        for (int k = 0; k < 8; k++)
        {
            uint64_t r = g_unitRing[(at - k + 8 * 1024) % 8];
            hf->log(g_mod, "CRASH at helldivers2.exe+0x32F6CE outside the guard: unit %d back in the objective walk: %016llx", k, (unsigned long long)r);
        }
        LogCrashSite(ep, "CRASH 0x32F6CE");
        /* 1.0.12: why the guard did not take it */
        Guard* why = g_guardTls != TLS_OUT_OF_INDEXES ? (Guard*)TlsGetValue(g_guardTls) : NULL;
        hf->log(g_mod, "CRASH 0x32F6CE: guard on this thread (%lu): tls %lu, block %p, depth %ld; walk calls so far %ld",
                (unsigned long)GetCurrentThreadId(), (unsigned long)g_guardTls, (void*)why, why ? (long)why->depth : -1L, (long)g_unitsChecked);
    }
    /* first-chance: the game may handle some itself, so up to three are named */
    else if (rip > (uintptr_t)exe && rip < (uintptr_t)exe + 0x4000000u && rip != (uintptr_t)exe + 0x32F6CEu && InterlockedIncrement(&other) <= 3)
        LogCrashSite(ep, "access violation in helldivers2.exe");
    return EXCEPTION_CONTINUE_SEARCH;
}

typedef void* (*HandleObjFn)(uint32_t handle); /* helldivers2.exe+0x9D8C0: a level object handle's object, or NULL */

static void ObjUnitDetour(void* a, uint32_t b, void* unit, void* d, uint32_t e)
{
    (void)g_lastUnitKey;
    {
        LONG at = InterlockedIncrement(&g_unitRingPos);
        g_unitRing[at % 8] = (uint64_t)(uintptr_t)unit;
    }
    InterlockedIncrement(&g_unitsChecked);
    Guard* g = ThreadGuard();
    if (!g || g->depth < 0 || g->depth >= GUARD_DEPTH) { g_objUnitOriginal(a, b, unit, d, e); return; }
    LONG my = g->depth;
    g->hit[my] = 0;
    RtlCaptureContext(&g->ctx[my]);
    if (g->hit[my])
    {
        g->hit[my] = 0;
        g->depth = my;
        HMODULE exe = GetModuleHandleA(NULL);
        uintptr_t r = g_guardRip;
        LONG n = InterlockedIncrement(&g_guardSaves);
        if (n <= 30) hf->log(g_mod, "objective setup: crash at %s+%#llx caught on objective %u, unit handle %#llx (walk level %ld): that unit and its children skipped, the game goes on (#%ld)",
                             (r > (uintptr_t)exe && r < (uintptr_t)exe + 0x4000000u) ? "helldivers2.exe" : "game.dll",
                             (unsigned long long)(r - ((r > (uintptr_t)exe && r < (uintptr_t)exe + 0x4000000u) ? (uintptr_t)exe : g_game)), b,
                             (unsigned long long)(uintptr_t)unit, (long)my, n);
        return;
    }
    g->depth = my + 1;
    {
        static volatile LONG firstLogged;
        if (InterlockedExchange(&firstLogged, 1) == 0)
            hf->log(g_mod, "objective unit walk: first guarded call on thread %lu (tls %lu, block %p)", (unsigned long)GetCurrentThreadId(), (unsigned long)g_guardTls, (void*)g);
    }
    g_objUnitOriginal(a, b, unit, d, e);
    g->depth = my;
}

/* 1.0.13: the D4+ landing crash, found with the crash dump (the guard reported depth 0: it is not in the unit walk).
 * The objective setup (game.dll 0x5D0DE0) lists the level objects an objective names (EngineApi+0x18 [+0x768]), asks
 * the level for each object's handle (EngineApi+0x50 [+0x30]) and reads that object's script data under key 0x2AA21BB6
 * through [[[EngineApi+0xB8]]]+0x10 = helldivers2.exe+0x32F6A0 (out, handle, 1, key), at game.dll 0x5D1546. From
 * difficulty 4 the Dark Fluid levels leave some of those objects out (their difficulty layers), so the handle names no
 * object: helldivers2.exe+0x9D8C0 returns NULL and 0x32F6A0 reads through it (+0x32F6CE). The detour asks the same
 * lookup first and, for a handle with no object, returns an empty result (16 zero bytes: no string), which the caller
 * already skips (0x5D1556 / 0x5D1564). */
#define EXE_SCRIPT_DATA 0x32F6A0u
#define EXE_SCRIPT_DATA_BYTES "44 89 44 24 18 4C 89 4C 24 20 55 53 56 57 41 56 41 57"
typedef void* (*ScriptReadFn)(void* out, uint32_t handle, uint32_t one, uint64_t key);
static ScriptReadFn g_scriptDataOriginal;
static volatile LONG g_scriptDataSkips;

/* 1.0.15: which level objects those are. At 0x5D1546 the caller still holds its loop in non-volatile registers: rsi the
 * objective's record ([ObjectiveManager+0x60] + i * 0x1078), r14 the u32 list of the objective unit's level object
 * indices (EngineApi+0x18 [+0x768]), rdi the position in it, rbp the level (EngineApi+0x18 [+0x710]; 0 = the unit's own
 * nodes instead). A naked entry stores them before any C code can reuse those registers, then jumps to the detour. */
uint64_t tsl_sd_rsi, tsl_sd_rdi, tsl_sd_r14, tsl_sd_rbp, tsl_sd_ret;
void* tsl_script_data_detour(void* out, uint32_t handle, uint32_t one, uint64_t key);
void tsl_script_data_entry(void);
__asm__(
    ".text\n"
    ".globl tsl_script_data_entry\n"
    "tsl_script_data_entry:\n"
    "    movq %rsi, tsl_sd_rsi(%rip)\n"
    "    movq %rdi, tsl_sd_rdi(%rip)\n"
    "    movq %r14, tsl_sd_r14(%rip)\n"
    "    movq %rbp, tsl_sd_rbp(%rip)\n"
    "    movq (%rsp), %rax\n"
    "    movq %rax, tsl_sd_ret(%rip)\n"
    "    jmp tsl_script_data_detour\n");

void* tsl_script_data_detour(void* out, uint32_t handle, uint32_t one, uint64_t key)
{
    static HandleObjFn handleObj;
    if (!handleObj) handleObj = (HandleObjFn)((uintptr_t)GetModuleHandleA(NULL) + 0x9D8C0u);
    if (out && !handleObj(handle))
    {
        memset(out, 0, 16);
        LONG n = InterlockedIncrement(&g_scriptDataSkips);
        if (n <= 40)
        {
            uint64_t rsi = tsl_sd_rsi, rdi = tsl_sd_rdi, r14 = tsl_sd_r14, rbp = tsl_sd_rbp, ret = tsl_sd_ret;
            uint32_t index = 0xFFFFFFFFu, objIndex = 0xFFFFFFFFu;
            uint64_t objs = 0, ent = 0, hash = 0;
            if (ret == g_game + 0x5D1549u)
            {
                if (r14) Rd((uintptr_t)r14 + 4u * (uintptr_t)rdi, &index, 4);
                HfObjectiveManager* m = hf_global_ObjectiveManager(g_mod);
                if (m && Rd((uintptr_t)m + 0x60, &objs, 8) && objs && rsi >= objs) objIndex = (uint32_t)((rsi - objs) / 0x1078u);
                uint64_t ents = 0;
                if (m && objIndex < 64 && Rd((uintptr_t)m + 0x50, &ents, 8) && ents && Rd((uintptr_t)ents + 8u * objIndex, &ent, 8) && ent) Rd((uintptr_t)ent, &hash, 8);
            }
            hf->log(g_mod, "script data: handle %#x has no object (key %#llx), from game.dll+%#llx: objective %u (entity %016llx), level %p object #%u (list position %llu): empty result, the caller skips it (#%ld)",
                    handle, (unsigned long long)key, (unsigned long long)(ret - g_game), objIndex, (unsigned long long)hash, (void*)rbp, index, (unsigned long long)rdi, n);
        }
        return out;
    }
    return g_scriptDataOriginal(out, handle, one, key);
}

static void HookScriptData(void)
{
    uintptr_t at = (uintptr_t)GetModuleHandleA(NULL) + EXE_SCRIPT_DATA;
    if (hf->code_matches(at, EXE_SCRIPT_DATA_BYTES) && hf->hook(g_mod, at, (void*)tsl_script_data_entry, (void**)&g_scriptDataOriginal) == 0)
        hf->log(g_mod, "hooked the script data read (helldivers2.exe+0x32F6A0): a dead object handle gets an empty result");
    else { g_scriptDataOriginal = NULL; hf->log(g_mod, "script data read (helldivers2.exe+0x32F6A0): not hooked"); }
}

static void HookDestroyGuard(void);

static void HookRestart(void)
{
    HookScriptData();
    HookDestroyGuard();
    (void)RVA_OBJ_UNITS;
    if (hf->code_matches(g_game + RVA_OBJ_WALK, OBJ_WALK_BYTES) &&
        hf->hook(g_mod, g_game + RVA_OBJ_WALK, (void*)ObjUnitDetour, (void**)&g_objUnitOriginal) == 0)
    {
        g_guardTls = TlsAlloc();
        hf->log(g_mod, "hooked the objective unit walk (D9 crash guard%s)", g_guardTls == TLS_OUT_OF_INDEXES ? ", but no TLS slot: unguarded" : ", a stack per thread");
        AddVectoredExceptionHandler(1, CrashNamer);
    }
    else { g_objUnitOriginal = NULL; hf->log(g_mod, "objective unit walk: not hooked"); }
    if (hf->code_matches(g_game + RVA_GEN_RESTART, GEN_RESTART_BYTES) &&
        hf->hook(g_mod, g_game + RVA_GEN_RESTART, (void*)RestartDetour, (void**)&g_restartOriginal) == 0)
        hf->log(g_mod, "hooked the generator restart request (diagnostics)");
    else { g_restartOriginal = NULL; hf->log(g_mod, "generator restart request: not hooked"); }
}

static void HookDispatch(void)
{
    HookRestart();
    if (hf->code_matches(g_game + RVA_GEN_RESET, GEN_RESET_BYTES) &&
        hf->hook(g_mod, g_game + RVA_GEN_RESET, (void*)ResetDetour, (void**)&g_resetOriginal) == 0)
        hf->log(g_mod, "hooked the generator reset (diagnostics)");
    else { g_resetOriginal = NULL; hf->log(g_mod, "generator reset: not hooked"); }
    if (hf->code_matches(g_game + RVA_PASS_DISPATCH, PASS_DISPATCH_BYTES) &&
        hf->hook(g_mod, g_game + RVA_PASS_DISPATCH, (void*)DispatchDetour, (void**)&g_dispOriginal) == 0)
        hf->log(g_mod, "hooked the generator pass dispatcher (diagnostics)");
    else { g_dispOriginal = NULL; hf->log(g_mod, "pass dispatcher: not hooked"); }
}

static void GenStampListDetour(void* rcx, void* rdx, void* pass)
{
    InsertObjectiveEntries((uintptr_t)pass);
    LogRestart(g_genCalls);
    g_genOriginal(rcx, rdx, pass);
    LogStampChoice((uintptr_t)rcx, (uintptr_t)pass, g_genCalls);
}

/* ---- 0.5.2 diagnostics: which later pass rejects the stamps ----
 * GenerateObjectiveLocations (0xF8F1D0) adds one place per placement attempt (count at block+0x11A7170, block =
 * [lg+0x2C8], lg = pass+0x18: HellForge's difficulty.c); SpreadLocations (0xF7C310) spreads them and on failure the level
 * is generated again. Both are only observed. */
#define RVA_GEN_OBJECTIVES 0xF8F1D0u
#define GEN_OBJECTIVES_BYTES "48 89 5C 24 20 55 56 57 41 54 41 55 41 56 41 57"
#define RVA_SPREAD 0xF7C310u
#define SPREAD_BYTES "48 8B C4 4C 89 40 18 48 89 50 10 48 89 48 08 55"
#define SPREAD_GENERATOR_OFFSET 0x58u
#define GENERATOR_PLACEMENT_FAILED 0x19B0EAu
#define STAMP_CLEARANCE_OFFSET 0x148u
typedef void (*PassFn)(void* rcx, void* rdx, void* pass);
static PassFn g_objOriginal, g_spreadOriginal;
static volatile LONG g_objCalls, g_spreadCalls;

/* 1.3.2: read-only generation measurements on the existing SpreadLocations hook; no new hook.
 * Reviewed offline: build-25480438 F285B0 (+F954 is u32 retries, +F958 is a POINTER to the first failing pass name),
 * F7CC0E/F7CC12 (pass+58 -> generator+19B0EA), and HellForge difficulty.c's level diagnostics/radii stub.
 * lg+2D70/74/78/7C are playable/border/fade/disk divided by 1024, NOT metre radii at +2D78/+2D8C.
 * lg+2D80 is the scale factor, +2D84/88 generation rect low/high, +2D8C disk+1 metres.
 * The locally available HellForge source predates the split into difficulty_maps.c/internals-difficulty.md.
 * Map type is [lg+2DE0]+1D (HellForge's diagnostic); lg+F950 marks a minimap/preview generation.
 * These layouts are statically reviewed, not an in-game validation of this release. Read failures stay explicit. */
typedef struct {
    uint64_t level, generator, type, firstFailure;
    uint32_t retry, rawRadii[8], readable;
    float radii[8];
    uint8_t difficulty, mapType, preview, failed;
} TcsGeneration;

static TcsGeneration ReadTcsGeneration(uintptr_t pass)
{
    TcsGeneration state = {0};
    state.difficulty = state.mapType = state.preview = state.failed = 255;
    if (pass && Rd(pass + 0x18, &state.level, 8) && state.level) state.readable |= 1;
    if (pass && Rd(pass + SPREAD_GENERATOR_OFFSET, &state.generator, 8) && state.generator) state.readable |= 2;
    if (state.readable & 1)
    {
        if (Rd((uintptr_t)state.level + 0xF9, &state.difficulty, 1)) state.readable |= 4;
        if (Rd((uintptr_t)state.level + 0x2DE0, &state.type, 8) && state.type &&
            Rd((uintptr_t)state.type + 0x1D, &state.mapType, 1)) state.readable |= 8;
        if (Rd((uintptr_t)state.level + 0x2D70, state.rawRadii, sizeof state.rawRadii))
        {
            memcpy(state.radii, state.rawRadii, sizeof state.radii);
            state.readable |= 16;
        }
        if (Rd((uintptr_t)state.level + 0xF954, &state.retry, 4)) state.readable |= 32;
        if (Rd((uintptr_t)state.level + 0xF958, &state.firstFailure, 8)) state.readable |= 64;
        if (Rd((uintptr_t)state.level + 0xF950, &state.preview, 1)) state.readable |= 256;
    }
    if ((state.readable & 2) && Rd((uintptr_t)state.generator + GENERATOR_PLACEMENT_FAILED, &state.failed, 1)) state.readable |= 128;
    return state;
}

/* 1.3.2: candidate coordinate interpretation, NOT a validated world pose. F7C34F/F7C3D8 use rcx+98 as the
 * location array and [rcx+D8] as its count; stride 108 (F7C5E1). Location+98 points to a placement, whose +90
 * is the LocationStampInfo (F7CB4A), +8 its stamp key; F7CB65 writes its XY, +8 is the angle passed to FC9440.
 * The array and field accesses are statically traced. Subtracting (1024,1024), XY axes, angle units/sign and the
 * pose surviving later passes are CANDIDATES, not verified world coordinates. Log raw bytes and calculated
 * corners, but never label a candidate margin PASS/FAIL. An unreadable/failed spread never yields a pose claim. */
static void LogTcsPositions(uintptr_t spread, LONG generation, LONG spreadCall, const TcsGeneration* state)
{
    uint64_t locations = 0, countPointer = 0;
    uint32_t count = 0, matched = 0;
    if (state->failed != 0 || !(state->readable & 128))
    {
        hf->log(g_mod, "tcs positions gen=%ld spread=%ld: unavailable (failed=%u; no stale positions accepted)", generation, spreadCall, state->failed);
        return;
    }
    if (!Rd(spread + 0x98, &locations, 8) || !locations || !Rd(spread + 0xD8, &countPointer, 8) || !countPointer ||
        !Rd((uintptr_t)countPointer, &count, 4) || count > 8192)
    {
        hf->log(g_mod, "tcs positions gen=%ld spread=%ld: unavailable (array=%#llx count_ptr=%#llx count=%u)", generation, spreadCall,
                (unsigned long long)locations, (unsigned long long)countPointer, count);
        return;
    }
    for (uint32_t index = 0; index < count; index++)
    {
        uint64_t placement = 0, item = 0, key = 0;
        uintptr_t location = (uintptr_t)locations + (uintptr_t)index * 0x108;
        if (!Rd(location + 0x98, &placement, 8) || !placement || !Rd((uintptr_t)placement + 0x90, &item, 8) || !item ||
            !Rd((uintptr_t)item + 8, &key, 8) || (key != kPorted[0].key && key != kPorted[1].key)) continue;
        matched++;
        uint32_t rawPose[3] = {0};
        float pose[3] = {0};
        if (!Rd((uintptr_t)placement, rawPose, sizeof rawPose))
        {
            hf->log(g_mod, "tcs pose gen=%ld spread=%ld key=%016llx: placement=%#llx unreadable", generation, spreadCall,
                    (unsigned long long)key, (unsigned long long)placement);
            continue;
        }
        memcpy(pose, rawPose, sizeof pose);
        hf->log(g_mod, "tcs pose gen=%ld spread=%ld key=%016llx location=%u placement=%#llx raw_xy_angle=(%.6g,%.6g,%.6g) bits=%08x/%08x/%08x CANDIDATE",
                generation, spreadCall, (unsigned long long)key, index, (unsigned long long)placement,
                (double)pose[0], (double)pose[1], (double)pose[2], rawPose[0], rawPose[1], rawPose[2]);
        if (!isfinite(pose[0]) || !isfinite(pose[1]) || !isfinite(pose[2]) || fabsf(pose[0]) > 4096.0f || fabsf(pose[1]) > 4096.0f || fabsf(pose[2]) > 100.0f)
        {
            hf->log(g_mod, "tcs fit gen=%ld spread=%ld: unknown (candidate pose out of diagnostic range)", generation, spreadCall);
            continue;
        }
        double worldX = (double)pose[0] - 1024.0, worldY = (double)pose[1] - 1024.0;
        double cosine = cos((double)pose[2]), sine = sin((double)pose[2]);
        double radius = (double)state->radii[0] * 1024.0;
        int haveRadius = (state->readable & 16) && isfinite(radius) && radius > 0.0 && radius <= 1024.0;
        hf->log(g_mod, "tcs world gen=%ld spread=%ld key=%016llx: candidate_xy=(%.3f,%.3f) distance=%.3f m origin_assumed=(1024,1024) angle_assumed=radians CANDIDATE",
                generation, spreadCall, (unsigned long long)key, worldX, worldY, hypot(worldX, worldY));
        if (!haveRadius)
        {
            hf->log(g_mod, "tcs fit gen=%ld spread=%ld: unknown (playable radius unreadable/invalid)", generation, spreadCall);
            continue;
        }
        for (int rectIndex = 0; rectIndex <= g_tcsLotCount; rectIndex++)
        {
            const float* bounds = rectIndex == g_tcsLotCount ? g_tcsAreaExtent : g_tcsLots[rectIndex];
            const char* label = rectIndex == g_tcsLotCount ? "circle_aabb" : rectIndex == 0 ? "lot" : "platform";
            double worst = 0.0;
            for (int corner = 0; corner < 4; corner++)
            {
                double localX = bounds[(corner & 1) ? 2 : 0], localY = bounds[(corner & 2) ? 3 : 1];
                double distance = hypot(worldX + cosine * localX - sine * localY, worldY + sine * localX + cosine * localY);
                if (distance > worst) worst = distance;
            }
            hf->log(g_mod, "tcs fit gen=%ld spread=%ld key=%016llx bounds=%s: worst_corner=%.3f playable=%.3f corner_excess=%+.3f m CANDIDATE (<=0 all four inside under pose assumptions)",
                    generation, spreadCall, (unsigned long long)key, label, worst, radius, worst - radius);
        }
        double outer = 0.0;
        for (int circleIndex = 0; circleIndex < g_tcsAreaN; circleIndex++)
        {
            const Circle* circle = &g_tcsArea[circleIndex];
            double distance = hypot(worldX + cosine * circle->x - sine * circle->y, worldY + sine * circle->x + cosine * circle->y) + circle->r;
            if (distance > outer) outer = distance;
        }
        hf->log(g_mod, "tcs fit gen=%ld spread=%ld key=%016llx: footprint_excess=%+.3f m CANDIDATE (<=0 entire circle union inside under pose assumptions)",
                generation, spreadCall, (unsigned long long)key, outer - radius);
    }
    hf->log(g_mod, "tcs positions gen=%ld spread=%ld: matched=%u locations=%u; spread-stage only, NOT final generation/terrain/extraction success",
            generation, spreadCall, matched, count);
}

static void LogTcsGeneration(uintptr_t spread, LONG generation, LONG spreadCall, const TcsGeneration* before, const TcsGeneration* after)
{
    static LONG lastGeneration = -1;
    static uint64_t lastLevel;
    static uint32_t lastRetry;
    if (g_tcsAreaN <= 0 || (generation == lastGeneration && before->level == lastLevel && before->retry == lastRetry)) return;
    lastGeneration = generation; lastLevel = before->level; lastRetry = before->retry;
    hf->log(g_mod, "tcs measure gen=%ld spread=%ld: level=%#llx generator=%#llx difficulty=%u map_type=%u preview=%u read_mask=%#x/%#x retry=%u->%u failed=%u->%u first_failure_ptr=%#llx->%#llx",
            generation, spreadCall, (unsigned long long)before->level, (unsigned long long)before->generator,
            before->difficulty, before->mapType, before->preview, before->readable, after->readable, before->retry, after->retry,
            before->failed, after->failed, (unsigned long long)before->firstFailure, (unsigned long long)after->firstFailure);
    hf->log(g_mod, "tcs radii gen=%ld: lg+2D70..2D8C raw=%08x/%08x/%08x/%08x/%08x/%08x/%08x/%08x",
            generation, after->rawRadii[0], after->rawRadii[1], after->rawRadii[2], after->rawRadii[3],
            after->rawRadii[4], after->rawRadii[5], after->rawRadii[6], after->rawRadii[7]);
    hf->log(g_mod, "tcs radii gen=%ld: readable=%u playable=%.3f border=%.3f fade=%.3f disk=%.3f m scale=%.6g rect_low/high=(%.3f,%.3f) disk_plus_1=%.3f m (static-reviewed; runtime check required)",
            generation, (after->readable & 16) != 0, (double)after->radii[0] * 1024.0, (double)after->radii[1] * 1024.0,
            (double)after->radii[2] * 1024.0, (double)after->radii[3] * 1024.0, (double)after->radii[4],
            (double)after->radii[5], (double)after->radii[6], (double)after->radii[7]);
    LogTcsPositions(spread, generation, spreadCall, after);
}

static uint64_t BlockOf(uintptr_t pass)
{
    uint64_t lg = 0, block = 0;
    if (!pass || !Rd(pass + 0x18, &lg, 8) || !lg || !Rd((uintptr_t)lg + 0x2C8, &block, 8)) return 0;
    return block;
}

static void ObjectivesDetour(void* rcx, void* rdx, void* pass)
{
    uint64_t block = BlockOf((uintptr_t)pass);
    uint32_t before = 0, after = 0;
    if (block) Rd((uintptr_t)block + 0x11A7170, &before, 4);
    g_objOriginal(rcx, rdx, pass);
    LONG c = InterlockedIncrement(&g_objCalls);
    if (c > 24 && c % 25) return;
    if (block) Rd((uintptr_t)block + 0x11A7170, &after, 4);
    uint64_t s = 0;
    uint32_t n = 0;
    uint8_t usedA[32] = {0}, usedB[16] = {0};
    if (Rd((uintptr_t)rcx + 0x20, &s, 8) && s && Rd((uintptr_t)s + 0xD4, &n, 4) && n <= 30)
    {
        Rd((uintptr_t)s + 0x7C, usedA, n);
        Rd((uintptr_t)s + 0x44, usedB, n < 16 ? n : 16);
    }
    char a[100] = {0}, b[50] = {0};
    for (uint32_t i = 0; i < n && i < 30; i++) { sprintf(a + 3 * i, "%02x ", usedA[i]); if (i < 16) sprintf(b + 3 * i, "%02x ", usedB[i]); }
    hf->log(g_mod, "objectives pass %ld (gen %ld): places %u -> %u; %u objective(s), used flags (30-layout) %s/ (game) %s", c, g_genCalls,
            before, after, n, a, b);
}

static void SpreadDetour(void* rcx, void* rdx, void* pass)
{
    LONG c = InterlockedIncrement(&g_spreadCalls);
    /* 1.3.2: every generation attempt, independent of the old sampled diagnostic. Reads only. */
    LONG generation = g_genCalls;
    TcsGeneration areaBefore = ReadTcsGeneration((uintptr_t)pass);
    int sample = c <= 40 || c % 25 == 0;
    uint64_t generator = 0;
    uint8_t failedBefore = 0, failedAfter = 0;
    /* SpreadLocations sets this flag at 0xF7CC12 when its location candidates are exhausted.
     * That branch skips the normal counter writebacks, so their values cannot report failure. */
    int haveFailureFlag = sample && pass && Rd((uintptr_t)pass + SPREAD_GENERATOR_OFFSET, &generator, 8) && generator &&
                          Rd((uintptr_t)generator + GENERATOR_PLACEMENT_FAILED, &failedBefore, 1);
    g_spreadOriginal(rcx, rdx, pass);
    TcsGeneration areaAfter = ReadTcsGeneration((uintptr_t)pass);
    LogTcsGeneration((uintptr_t)rcx, generation, c, &areaBefore, &areaAfter);
    if (!sample) return;
    if (haveFailureFlag && Rd((uintptr_t)generator + GENERATOR_PLACEMENT_FAILED, &failedAfter, 1))
    {
        uint64_t level = 0;
        uint8_t difficulty = 0;
        if (Rd((uintptr_t)pass + 0x18, &level, 8) && level) Rd((uintptr_t)level + 0xF9, &difficulty, 1);
        hf->log(g_mod, "spread pass %ld (gen %ld): level %#llx difficulty %u, placement failed %u -> %u",
                c, g_genCalls, (unsigned long long)level, (unsigned)difficulty, (unsigned)failedBefore, (unsigned)failedAfter);
    }
    /* 0.8.5: what SpreadLocations writes back at its end (0xF7D480..0xF7D4BE): through the pointers at rcx +0xD8,
     * +0xE8, +0xF8, +0x108, +0x118, five u32 (r14d, 0, [rsp+0x60], [rbp-0x74], [rsp+0x64]); and the level and kind
     * counters it reads at the start (+0x40, +0x50, +0x60 pointers, +0x68). Logged for the first 40 passes, then
     * every 25th, to see what differs between a spread that keeps the level and one that has it generated again. */
    {
        uint32_t v[9] = {0};
        static const uint32_t offs[5] = {0xD8, 0xE8, 0xF8, 0x108, 0x118};
        for (int i = 0; i < 5; i++)
        {
            uint64_t ptr = 0;
            if (Rd((uintptr_t)rcx + offs[i], &ptr, 8) && ptr) Rd((uintptr_t)ptr, &v[i], 4);
        }
        uint64_t p40 = 0, p50 = 0, p60 = 0;
        if (Rd((uintptr_t)rcx + 0x40, &p40, 8) && p40) Rd((uintptr_t)p40, &v[5], 4);
        if (Rd((uintptr_t)rcx + 0x50, &p50, 8) && p50) Rd((uintptr_t)p50, &v[6], 4);
        if (Rd((uintptr_t)rcx + 0x60, &p60, 8) && p60) Rd((uintptr_t)p60, &v[7], 4);
        Rd((uintptr_t)rcx + 0x68, &v[8], 4);
        hf->log(g_mod, "spread pass %ld (gen %ld, objectives pass %ld): out d8=%u e8=%u f8=%u 108=%u 118=%u | in 40=%u 50=%u 60=%u 68=%u", c,
                g_genCalls, g_objCalls, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8]);
    }
}

/* Unit handle -> resource, recorded at World.spawn_unit (helldivers2.exe WorldSpawnUnit: +0x08 of the unit object is its
 * handle), so a queued unit that no longer exists can still be named. */
static struct { uint32_t handle; uint64_t resource; } g_spawned[16384];
static HfFn_WorldSpawnUnit g_spawnOriginal;
static int g_resOffset = -1;

/* The current TCS mission (its Deactivate Termicide Tower objective id) and when it began; set by OpenTcsObjectives. */
static uint32_t g_missionId;
static ULONGLONG g_missionTick;
static void* SpawnUnitDetour(void* world, const uint64_t* resource, const uint64_t* name, const float* pose, uint32_t s5, uint64_t s6, uint8_t s7, uint64_t s8)
{
    /* 1.0.24: a unit spawned from a resource the engine cannot have draws as its magenta "?" stand-in (fences and
     * gates blown up in the TCS stamps, 1.0.23 test: their debris). Each such resource is named once. */
    if (resource && *resource)
    {
        static HfFn_CanGetResource can;
        static uint64_t named[256];
        static uint32_t nNamed;
        if (!can) can = hf_fn_CanGetResource(g_mod);
        if (can && !can(0xE0A48D0BE9A7453Full, *resource))
        {
            uint32_t k = 0;
            while (k < nNamed && named[k] != *resource) k++;
            if (k == nNamed && nNamed < 256)
            {
                named[nNamed++] = *resource;
                hf->log(g_mod, "spawn unit: resource %016llx is not available (drawn as \"?\"), %llu ms into the mission (#%u)", (unsigned long long)*resource,
                        (unsigned long long)(g_missionTick ? GetTickCount64() - g_missionTick : 0), nNamed);
            }
        }
    }
    void* uo = g_spawnOriginal(world, resource, name, pose, s5, s6, s7, s8);
    if (uo && resource && g_resOffset == -1)
    {
        /* where the unit object keeps its resource name, to name units the guard skips */
        for (int o = 0x10; o < 0x400; o += 8)
        {
            uint64_t v = 0;
            if (Rd((uintptr_t)uo + o, &v, 8) && v == *resource) { g_resOffset = o; break; }
        }
        if (g_resOffset < 0) g_resOffset = -2; /* not found in the first unit: give up */
    }
    if (uo && resource)
    {
        uint32_t h = *(volatile uint32_t*)((uintptr_t)uo + 8);
        g_spawned[h & 16383].handle = h;
        g_spawned[h & 16383].resource = *resource;
    }
    return uo;
}

/* 1.0.20: the Deactivate TCS mission crashed every time a while in (1.0.18-1.0.19, D4 and D11, Meridia too) at
 * helldivers2.exe+0x20d81e / +0x20d8dc. That function (sub, count, ids) frees ids of a world subsystem (world
 * +0x2308b8: id-indexed 0x38-byte entries at +0xF8, count +0xF0); EngineApi+0x140 slot 0x28 jumps to it, slot 0x30 is
 * its "is this id valid". game.dll+0x13df260 (a command of the queue run by 0x13d8fe0) asks slot 0x30, but frees the
 * id in [object+8] through slot 0x28 whether it is valid or not; the crashing ids were unit handles (0x400123,
 * 0x40043a, 0x40040f: generation 1 << 22 | index), far past the count. The detour drops ids that slot 0x30 would
 * refuse, logs them with the unit a handle names, and frees the rest as before. */
#define EXE_FREE_IDS 0x20D730u
#define EXE_FREE_IDS_BYTES "48 8B C4 55 53 57 48 8D A8 38 F8 FF FF 48 81 EC B0 08 00 00"
typedef void* (*FreeIdsFn)(void* sub, uint32_t count, const uint32_t* ids);
static FreeIdsFn g_freeIdsOriginal;
static volatile LONG g_freeIdsSkips;

static void* FreeIdsDetour(void* sub, uint32_t count, const uint32_t* ids)
{
    if (!sub || !ids || count == 0 || count > 256) return g_freeIdsOriginal(sub, count, ids);
    uint32_t have = *(volatile uint32_t*)((uintptr_t)sub + 0xF0);
    uint8_t* entries = *(uint8_t* volatile*)((uintptr_t)sub + 0xF8);
    uint32_t keep[256], k = 0;
    for (uint32_t i = 0; i < count; i++)
    {
        uint32_t id = ids[i];
        if (entries && id < have && *(uint64_t*)(entries + (uintptr_t)id * 0x38u)) { keep[k++] = id; continue; }
        LONG n = InterlockedIncrement(&g_freeIdsSkips);
        if (n <= 40)
        {
            static HandleObjFn handleObj;
            if (!handleObj) handleObj = (HandleObjFn)((uintptr_t)GetModuleHandleA(NULL) + 0x9D8C0u);
            void* uo = handleObj(id);
            uint64_t res = 0;
            if (uo && g_resOffset >= 0) Rd((uintptr_t)uo + (uintptr_t)g_resOffset, &res, 8);
            if (!res && g_spawned[id & 16383].handle == id) res = g_spawned[id & 16383].resource;
            uintptr_t ret = (uintptr_t)__builtin_return_address(0);
            hf->log(g_mod, "free ids (helldivers2.exe+0x20D730): id %#x is not one of the %u ids (from %s+%#llx): skipped, the rest freed (#%ld); "
                           "as a unit handle: %s, resource %016llx",
                    id, have, ret >= g_game && ret < g_game + 0x4000000u ? "game.dll" : "exe",
                    (unsigned long long)(ret >= g_game && ret < g_game + 0x4000000u ? ret - g_game : ret - (uintptr_t)GetModuleHandleA(NULL)), n,
                    uo ? "a live unit" : "no unit", (unsigned long long)res);
        }
    }
    if (k == count) return g_freeIdsOriginal(sub, count, ids);
    if (!k) return NULL;
    return g_freeIdsOriginal(sub, k, keep);
}

/* 1.0.20: the same subsystem's other id user, slot 0x20 (exe+0x312BF0 -> 0x20DBF0, "stop", game.dll+0x13DF3A6 sends
 * one id when an effect record's flag 8 is clear), crashed the same way at exe+0x20DD52 (id 0x4000a6, 1.0.19 test). It
 * takes a fourth argument that may run parallel to the ids, so a call with any id the subsystem does not have is
 * skipped whole rather than filtered. Root cause (same for both): the game's entity data still names particle effects
 * that were only in the deleted stamp archives (08f150a6..., e8c859f5..., 7b7e55cb...); their spawn fails and the effect
 * record keeps a stale id. The resource pack is to carry them; this guard stays for anything else. */
#define EXE_STOP_IDS 0x20DBF0u
#define EXE_STOP_IDS_BYTES "48 8B C4 4C 89 48 20 4C 89 40 18 89 50 10 55 53 57 48 8D A8 58 F6 FF FF"
typedef void* (*StopIdsFn)(void* sub, uint32_t count, const uint32_t* ids, void* extra);
static StopIdsFn g_stopIdsOriginal;

static void* StopIdsDetour(void* sub, uint32_t count, const uint32_t* ids, void* extra)
{
    if (!sub || !ids || count == 0 || count > 4096) return g_stopIdsOriginal(sub, count, ids, extra);
    uint32_t have = *(volatile uint32_t*)((uintptr_t)sub + 0xF0);
    uint8_t* entries = *(uint8_t* volatile*)((uintptr_t)sub + 0xF8);
    for (uint32_t i = 0; i < count; i++)
    {
        uint32_t id = ids[i];
        if (entries && id < have && *(uint64_t*)(entries + (uintptr_t)id * 0x38u)) continue;
        LONG n = InterlockedIncrement(&g_freeIdsSkips);
        if (n <= 40)
        {
            uintptr_t ret = (uintptr_t)__builtin_return_address(0);
            hf->log(g_mod, "stop ids (helldivers2.exe+0x20DBF0): id %#x (position %u of %u) is not one of the %u ids (from exe+%#llx): the whole call skipped (#%ld)",
                    id, i, count, have, (unsigned long long)(ret - (uintptr_t)GetModuleHandleA(NULL)), n);
        }
        return NULL;
    }
    return g_stopIdsOriginal(sub, count, ids, extra);
}

static void HookDestroyGuard(void)
{
    uintptr_t at = (uintptr_t)GetModuleHandleA(NULL) + EXE_FREE_IDS;
    if (hf->code_matches(at, EXE_FREE_IDS_BYTES) && hf->hook(g_mod, at, (void*)FreeIdsDetour, (void**)&g_freeIdsOriginal) == 0)
        hf->log(g_mod, "hooked the world id free (helldivers2.exe+0x20D730): ids it does not have are skipped");
    else { g_freeIdsOriginal = NULL; hf->log(g_mod, "world id free (helldivers2.exe+0x20D730): not hooked"); }
    at = (uintptr_t)GetModuleHandleA(NULL) + EXE_STOP_IDS;
    if (hf->code_matches(at, EXE_STOP_IDS_BYTES) && hf->hook(g_mod, at, (void*)StopIdsDetour, (void**)&g_stopIdsOriginal) == 0)
        hf->log(g_mod, "hooked the world id stop (helldivers2.exe+0x20DBF0): a call with an id it does not have is skipped");
    else { g_stopIdsOriginal = NULL; hf->log(g_mod, "world id stop (helldivers2.exe+0x20DBF0): not hooked"); }
}

/* 0.5.8: a guard on the crash itself instead of a scan at the function's entry (0.5.7's scan misread the queue). At
 * 0xFDA6DA the loop takes the unit's "entity" string (mov rcx,[rax]; mov rax,-1) and measures it; a unit without one
 * gives NULL there. The 10 bytes jump to a stub that, for NULL, records the unit (edi) and goes on with the next entry
 * (0xFDAAB6: add rsi,8 ...), else does the same two instructions and goes back to the length loop (0xFDA6E4). */
#define RVA_ENTITY_STRING 0xFDA6DAu
#define ENTITY_STRING_BYTES "48 8B 08 48 C7 C0 FF FF FF FF 48 FF C0 44"
#define RVA_ENTITY_NEXT 0xFDAAB6u
#define RVA_ENTITY_STRLEN 0xFDA6E4u
static volatile uint32_t g_nullEntity[2 + 64]; /* [1] how many units had no entity string, [2 + n % 64] their handles */
static uint32_t g_nullLogged;

static uint8_t* AllocNear(uintptr_t target, size_t size)
{
    SYSTEM_INFO si;
    GetSystemInfo(&si);
    uintptr_t g = si.dwAllocationGranularity;
    for (uintptr_t d = g; d < 0x7FF00000ull; d += g)
    {
        uintptr_t tries[2] = {(target - d) & ~(g - 1), (target + d) & ~(g - 1)};
        for (int k = 0; k < 2; k++)
        {
            void* p = VirtualAlloc((void*)tries[k], size, MEM_RESERVE | MEM_COMMIT, PAGE_EXECUTE_READWRITE);
            if (p) return (uint8_t*)p;
        }
    }
    return NULL;
}

static void GuardEntityString(void)
{
    uintptr_t site = g_game + RVA_ENTITY_STRING;
    if (!hf->code_matches(site, ENTITY_STRING_BYTES)) { hf->log(g_mod, "entity string guard: not the reviewed code: not placed"); return; }
    uint8_t* stub = AllocNear(site, 0x1000);
    if (!stub) { hf->log(g_mod, "entity string guard: no memory near game.dll: not placed"); return; }
    uint8_t c[80];
    size_t n = 0;
    uint64_t next = g_game + RVA_ENTITY_NEXT, strl = g_game + RVA_ENTITY_STRLEN, slot = (uint64_t)(uintptr_t)g_nullEntity;
    const uint8_t a1[] = {0x48, 0x8B, 0x08, 0x48, 0x85, 0xC9, 0x75, 0x25}; /* mov rcx,[rax]; test rcx,rcx; jnz ok (+0x25: 10+13+14) */
    memcpy(c + n, a1, sizeof a1); n += sizeof a1;
    c[n++] = 0x48; c[n++] = 0xB8; memcpy(c + n, &slot, 8); n += 8;        /* mov rax, &g_nullEntity      (10) */
    c[n++] = 0x8B; c[n++] = 0x48; c[n++] = 0x04;                           /* mov ecx, [rax+4]            (3)  */
    c[n++] = 0x83; c[n++] = 0xE1; c[n++] = 0x3F;                           /* and ecx, 63                 (3)  */
    c[n++] = 0x89; c[n++] = 0x7C; c[n++] = 0x88; c[n++] = 0x08;            /* mov [rax+rcx*4+8], edi      (4)  */
    c[n++] = 0xFF; c[n++] = 0x40; c[n++] = 0x04;                           /* inc dword [rax+4]           (3)  */
    c[n++] = 0xFF; c[n++] = 0x25; memset(c + n, 0, 4); n += 4; memcpy(c + n, &next, 8); n += 8; /* jmp [rip] -> next (14) */
    const uint8_t a2[] = {0x48, 0xC7, 0xC0, 0xFF, 0xFF, 0xFF, 0xFF};       /* ok: mov rax,-1 */
    memcpy(c + n, a2, sizeof a2); n += sizeof a2;
    c[n++] = 0xFF; c[n++] = 0x25; memset(c + n, 0, 4); n += 4; memcpy(c + n, &strl, 8); n += 8; /* jmp [rip] -> length loop */
    memcpy(stub, c, n);
    FlushInstructionCache(GetCurrentProcess(), stub, n);
    int64_t rel = (int64_t)(uintptr_t)stub - (int64_t)(site + 5);
    if (rel > INT32_MAX || rel < INT32_MIN) { hf->log(g_mod, "entity string guard: stub out of reach: not placed"); return; }
    uint8_t patch[10] = {0xE9, 0, 0, 0, 0, 0x90, 0x90, 0x90, 0x90, 0x90};
    int32_t r32 = (int32_t)rel;
    memcpy(patch + 1, &r32, 4);
    if (hf->write(site, patch, sizeof patch) == 0) hf->log(g_mod, "entity string guard placed at game.dll+%#x (stub %p)", RVA_ENTITY_STRING, (void*)stub);
    else hf->log(g_mod, "entity string guard: write refused");
}

/* From the game thread: name the units the guard skipped (their resource, read from the unit object). */
static void ReportNullEntities(void)
{
    uint32_t count = g_nullEntity[1];
    if (count == g_nullLogged) return;
    HfFn_UnitFromHandle unitOf = hf_fn_UnitFromHandle(g_mod);
    uint32_t from = count - g_nullLogged > 64 ? count - 64 : g_nullLogged;
    for (uint32_t k = from; k < count; k++)
    {
        uint32_t unit = g_nullEntity[2 + (k & 63)];
        uint64_t res = 0;
        void* uo = unitOf ? unitOf(unit) : NULL;
        if (uo && g_resOffset >= 0) Rd((uintptr_t)uo + (uintptr_t)g_resOffset, &res, 8);
        if (!res && g_spawned[unit & 16383].handle == unit) res = g_spawned[unit & 16383].resource;
        hf->log(g_mod, "entity string guard: skipped #%u unit %08x: unit resource %016llx%s", k + 1, unit, (unsigned long long)res,
                uo ? "" : " (unit gone)");
    }
    g_nullLogged = count;
}

static void HookDiagnostics(void)
{
    if (hf->code_matches(g_game + RVA_GEN_OBJECTIVES, GEN_OBJECTIVES_BYTES) &&
        hf->hook(g_mod, g_game + RVA_GEN_OBJECTIVES, (void*)ObjectivesDetour, (void**)&g_objOriginal) == 0)
        hf->log(g_mod, "hooked GenerateObjectiveLocations (diagnostics)");
    else { g_objOriginal = NULL; hf->log(g_mod, "GenerateObjectiveLocations: not hooked"); }
    if (hf->code_matches(g_game + RVA_SPREAD, SPREAD_BYTES) &&
        hf->hook(g_mod, g_game + RVA_SPREAD, (void*)SpreadDetour, (void**)&g_spreadOriginal) == 0)
        hf->log(g_mod, "hooked SpreadLocations (diagnostics)");
    else { g_spreadOriginal = NULL; hf->log(g_mod, "SpreadLocations: not hooked"); }
    GuardEntityString();
    HookDispatch();
    if (hf_hook_WorldSpawnUnit(g_mod, SpawnUnitDetour, &g_spawnOriginal, 0) == 0) hf->log(g_mod, "hooked WorldSpawnUnit (unit names for the guard)");
}

static void HookGenerator(void)
{
    if (g_hookTried || !g_game) return;
    g_hookTried = 1;
    if (!hf->code_matches(g_game + RVA_GEN_STAMP_LIST, GEN_STAMP_LIST_BYTES))
    {
        hf->log(g_mod, "GenerateMissionStampList is not the reviewed code: no hook, the stamps get no objective types");
        return;
    }
    if (hf->hook(g_mod, g_game + RVA_GEN_STAMP_LIST, (void*)GenStampListDetour, (void**)&g_genOriginal) != 0)
    {
        hf->log(g_mod, "GenerateMissionStampList: hook refused");
        g_genOriginal = NULL;
        return;
    }
    hf->log(g_mod, "hooked GenerateMissionStampList (game.dll+%#x)", RVA_GEN_STAMP_LIST);
    HookDiagnostics();
}

/* ---- 0.6.1: the stamps' own shape records ----
 * A location item's +0x00 points at its stamp's shape record (the stamp key 8 bytes before it): a header of
 * {pointer, count} arrays, the first the collision circles (the ground they flatten), the others rectangles, entry
 * points, splines, extensions and proxies (proxies: invisible collision units). Items copied from the ICBM stamp would
 * keep the ICBM's record: its two small circles (the stamp stands on unflattened ground) and its proxies (invisible
 * walls). Each TCS stamp gets its own record: its circles (2024 or tcs_area.txt), every other array empty.
 * The circle layout is read from the ICBM's record, whose two circles are known (generated_stamp_settings). */
#define SHAPE_HEADER 0xD8u /* 0.8.3: the whole record (the file's 0xE0 entry less its key); 0x80 left +0x80..+0xD7 to the circles */

static int FindFloat(const uint8_t* b, size_t n, float v, size_t from)
{
    for (size_t o = from; o + 4 <= n; o += 4)
    {
        float f;
        memcpy(&f, b + o, 4);
        if (f > v - 0.01f && f < v + 0.01f) return (int)o;
    }
    return -1;
}

/* A shape record for one port, built from the template's (ICBM) layout; NULL when the layout is not understood. */
static uint64_t MakeShape(const uint8_t* tplItem, uint64_t key, size_t p)
{
    uint64_t shape = 0, circles = 0, n = 0;
    memcpy(&shape, tplItem, 8);
    uint8_t head[SHAPE_HEADER], c[0x80];
    if (!shape || !Rd((uintptr_t)shape, head, sizeof head)) return 0;
    memcpy(&circles, head, 8); memcpy(&n, head + 8, 8);
    if (!circles || n != 2 || !Rd((uintptr_t)circles, c, sizeof c)) { hf->log(g_mod, "shape: the template has %llu circles, not the ICBM's 2", (unsigned long long)n); return 0; }
    int x0 = FindFloat(c, sizeof c, 3.69027901f, 0), y0 = FindFloat(c, sizeof c, -5.00320387f, 0), r0 = FindFloat(c, sizeof c, 39.1407433f, 0);
    int x1 = FindFloat(c, sizeof c, -15.1819553f, 4);
    if (x0 != 0 || y0 < 0 || r0 < 0 || x1 <= 0) { hf->log(g_mod, "shape: circle layout not recognised (x %d y %d r %d next %d)", x0, y0, r0, x1); return 0; }
    size_t stride = (size_t)x1;
    const Circle* src = kPorted[p].circles;
    size_t count = kPorted[p].count;
    if (strstr(kPorted[p].name, "Deactivate TCS site"))
    {
        LoadTcsArea();
        if (g_tcsAreaN > 0) { src = g_tcsArea; count = (size_t)g_tcsAreaN; }
    }
    uint8_t* block = VirtualAlloc(NULL, 8 + SHAPE_HEADER + count * stride, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!block) return 0;
    memcpy(block, &key, 8);
    uint8_t* h = block + 8;
    memcpy(h, head, SHAPE_HEADER);
    uint8_t* arr = h + SHAPE_HEADER;
    for (size_t i = 0; i < count; i++)
    {
        memcpy(arr + i * stride, c, stride); /* the template circle: its flattening fields */
        memcpy(arr + i * stride + x0, &src[i].x, 4);
        memcpy(arr + i * stride + y0, &src[i].y, 4);
        memcpy(arr + i * stride + r0, &src[i].r, 4);
    }
    uint64_t a = (uint64_t)(uintptr_t)arr, cnt = count;
    memcpy(h, &a, 8); memcpy(h + 8, &cnt, 8);
    /* every other {pointer, count} pair of the header emptied: no rectangles, entry points, splines, extensions, proxies */
    char cleared[160] = {0};
    size_t cl = 0;
    /* +0x10..+0x5F: rectangles, entry points, splines, extensions, proxies (the ICBM's 7 at +0x50). Not +0x70: its
     * one entry is the rotation types (2024: random for these stamps too); 0.6.2 emptied it and no stamp could be
     * placed (the map regenerated forever). */
    for (size_t o = 0x10; o + 16 <= 0x60; o += 8)
    {
        uint64_t ptr, num;
        memcpy(&ptr, h + o, 8); memcpy(&num, h + o + 8, 8);
        if (ptr > 0x10000 && ptr < 0x7FFFFFFFFFFFull && num > 0 && num < 0x10000)
        {
            uint64_t z = 0;
            memcpy(h + o, &z, 8); memcpy(h + o + 8, &z, 8);
            cl += (size_t)snprintf(cleared + cl, sizeof cleared - cl, " +%#zx(%llu)", o, (unsigned long long)num);
            o += 8;
        }
    }
    /* 0.8.3: the rest as the 2024 record of these stamps (generated_stamp_settings.dl_bin of 2024-06-01, decrypted):
     * +0x60 stays 1; the sub-level list (+0x68 level hash, +0x70 pointer, +0x78 count) empty, where the ICBM's held its
     * own level b96fe7bf... once, so every ported site also placed an ICBM level whose packages the mission never loads
     * (the purple ground); the five lists at +0x80..+0xCF empty; +0xD0 0. 186 current stamps have exactly this. */
    memset(h + 0x68, 0, 0x18);
    memset(h + 0x80, 0, 0x50);
    memset(h + 0xD0, 0, 8);
    char hx[SHAPE_HEADER * 2 + 1] = {0};
    for (size_t k = 0; k < SHAPE_HEADER; k++) sprintf(hx + 2 * k, "%02x", head[k]);
    hf->log(g_mod, "shape: %s: %zu circles (stride %zu, x %d y %d r %d), cleared%s; template header %s", kPorted[p].name, count, stride, x0, y0,
            r0, cl ? cleared : " nothing", hx);
    return (uint64_t)(uintptr_t)h;
}

/* Location items for the TCS stamps: copies of the template stamp's (Launch ICBM) item with the TCS stamp's key and
 * its own shape record, appended to the template's group. The game's own items stay as they are. */
static void PlaceItems(uintptr_t pass, uint64_t templateKey)
{
    ReadGroups(HolderOf(pass));
    uint8_t tpl[LOCATION_ITEM];
    Group* group = FindItem(templateKey, tpl);
    if (!group) { hf->log(g_mod, "items: the template stamp %016llx has no location item: nothing placed", (unsigned long long)templateKey); g_itemsPlaced = -1; return; }
    float tr[4];
    uint32_t level = 0, flags = 0;
    memcpy(tr, tpl + 0xD8, sizeof tr); memcpy(&level, tpl + 0x60, 4); memcpy(&flags, tpl + 0xE8, 4);
    hf->log(g_mod, "items: template stamp %016llx in set %08x group %08x (%u items): radius %.1f centre %.1f,%.1f radius %.1f, level word %08x, flags %08x",
            (unsigned long long)templateKey, group->set, group->id, group->n, (double)tr[0], (double)tr[1], (double)tr[2], (double)tr[3], level, flags);
    uint32_t done = 0;
    for (size_t p = 0; p < PORTED_COUNT; p++)
    {
        uint64_t key = kPorted[p].key;
        /* No item for the record-only stamp: it has no level and no package in the 2024 build either, so the 2024 game
         * never placed it; placed, it showed the missing-unit "?" on flat ground and spawned no objective. */
        if (strstr(kPorted[p].name, "records only")) { done++; continue; }
        if (FindItem(key, NULL)) { done++; continue; }
        uint8_t item[LOCATION_ITEM];
        /* The template's own bounding radius and centre (+0xD8..+0xE4) are kept. Never change them: with the stamps'
         * 2024 outer radii (143-187 m) SpreadLocations failed. The footprint is the shape record's circles. */
        float radius = 0.0f;
        memcpy(&radius, tpl + 0xD8, 4);
        memcpy(item, tpl, sizeof item);
        memcpy(item + 8, &key, 8);
        uint64_t own = MakeShape(tpl, key, p);
        if (own) memcpy(item, &own, 8);
        /* Every difficulty. The level word (+0x60, bit n admits level n) of the ICBM template is 0x3FE, levels 1-9
         * only, so at 10 and 11 the stamps were never offered and the map regenerated forever. */
        uint32_t levels = 0xFFFEu;
        memcpy(item + 0x60, &levels, 4);
        /* The stamps' own 2024 registration (generated_location_groups of 2024-06-01), carried to this build's layout
         * by the 341 stamps both builds have (memory = this build's file + 8): +0x110 category 4 (ICBM 6), +0x15C
         * 0x050000FF, +0x160 0x434 (ICBM 0x430), the second list (+0x100) empty, subregion clearance 24 m. +0x138
         * (SubRegionType) was 18 in 2024, SubRegionType_Bugs; it is 0 here, as the ICBM's: no subregion requirement. */
        {
            uint32_t category = 4, c138 = 0, w15c = 0x050000FFu, w160 = 0x434u;
            float clearance = 24.0f;
            memcpy(item + 0x110, &category, 4);
            memcpy(item + 0x138, &c138, 4);
            memcpy(item + STAMP_CLEARANCE_OFFSET, &clearance, 4);
            memcpy(item + 0x15C, &w15c, 4);
            memcpy(item + 0x160, &w160, 4);
            memset(item + 0x100, 0, 16);
        }
        uint32_t n = group->n;
        uint8_t* fresh = VirtualAlloc(NULL, (size_t)(n + 1) * LOCATION_ITEM, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (!fresh || !Rd((uintptr_t)group->list, fresh, (size_t)n * LOCATION_ITEM)) { if (fresh) VirtualFree(fresh, 0, MEM_RELEASE); continue; }
        memcpy(fresh + (size_t)n * LOCATION_ITEM, item, LOCATION_ITEM);
        uint64_t list = (uint64_t)(uintptr_t)fresh;
        uint32_t count = n + 1;
        /* the list first, then the larger count: a reader sees the old count, or the new list with it */
        if (hf->write(group->at + 8, &list, 8) != 0 || hf->write(group->at + 0x10, &count, 4) != 0)
        {
            hf->log(g_mod, "items: %s: refused", kPorted[p].name);
            continue;
        }
        group->list = list;
        group->n = count;
        done++;
        float clearance = 0.0f;
        memcpy(&clearance, item + STAMP_CLEARANCE_OFFSET, 4);
        hf->log(g_mod, "items: %s placed in group %08x (radius %.1f, subregion clearance %.1f)",
                kPorted[p].name, group->id, (double)radius, (double)clearance);
    }
    g_itemsPlaced = done == PORTED_COUNT ? 1 : -1;
}

/* ---- the TCS objectives ----
 * An objective's state is [ObjectiveManager+0x60] + i * 0x1078 + 0x1018, copied from the replicated record [+0x68] +
 * i * 0x64 + 0x20: 0 open, 1 not yet open (start_inactive), 2/3 over. 0x4D7FC0(_, id) -> 0x5D80F0 opens one (1 -> 0);
 * id is the objective's entity id ([+0x50][i] + 8). */
#define ENT_TCS_DEACTIVATE 0x4BAC90C3B06A45D2ull /* Deactivate Termicide Tower objective, behaviour 385 */
#define ENT_TCS_EGGS 0x178183C8C74C6EBAull       /* Destroy Mutated Eggs objective, behaviour 386 */
#define RVA_OBJ_OPEN 0x4D7FC0u
#define OBJ_OPEN_BYTES "48 83 EC 28 3B 15"
typedef void (*ObjOpenFn)(void* unused, uint32_t id);

/* Each TCS objective's own units (record +8 count, unit handles at +0x10 + 16 * k), named by resource, when the
 * mission's objectives appear, 20 s in, and whenever a TCS objective changes. 0x4D7C00 (which objective a behaviour's
 * entity belongs to) takes the first objective whose record lists the entity's unit. */
static void DumpTcsUnits(uint32_t i, uint64_t objs, const char* name, const char* why)
{
    uintptr_t rec = (uintptr_t)objs + (uintptr_t)i * 0x1078u;
    uint32_t count = 0;
    if (!Rd(rec + 8, &count, 4)) return;
    static HandleObjFn handleObj;
    if (!handleObj) handleObj = (HandleObjFn)((uintptr_t)GetModuleHandleA(NULL) + 0x9D8C0u);
    char line[1600];
    size_t at = 0;
    line[0] = 0;
    uint32_t shown = count < 48 ? count : 48;
    for (uint32_t k = 0; k < shown && at < sizeof line - 40; k++)
    {
        uint32_t unit = 0;
        uint64_t res = 0;
        Rd(rec + 0x10u + 16u * k, &unit, 4);
        void* uo = unit ? handleObj(unit) : NULL;
        if (uo && g_resOffset >= 0) Rd((uintptr_t)uo + (uintptr_t)g_resOffset, &res, 8);
        at += (size_t)snprintf(line + at, sizeof line - at, " %x:%04llx", unit, (unsigned long long)(res >> 48));
    }
    hf->log(g_mod, "TCS objective %u (%s) units, %s: %u (handle:resource top 16 bits; 7a0d = button, 87da = pillar, dda9 = deactivate marker, 5d9c = egg marker, 4804 = egg cluster)%s",
            i, name, why, count, line);
}

static void WatchTcsObjectives(void)
{
    static uint32_t lastId[16], lastState[16], lastStep[16];
    static ULONGLONG dumped20[16];
    static LONG logged;
    if (logged > 600) return;
    HfObjectiveManager* m = hf_global_ObjectiveManager(g_mod);
    uint32_t n = 0;
    uint64_t ents = 0, objs = 0, net = 0;
    if (!m || !Rd((uintptr_t)m + 0x24, &n, 4) || n == 0 || n > 16) return;
    if (!Rd((uintptr_t)m + 0x50, &ents, 8) || !ents || !Rd((uintptr_t)m + 0x60, &objs, 8) || !objs || !Rd((uintptr_t)m + 0x68, &net, 8) || !net) return;
    for (uint32_t i = 0; i < n; i++)
    {
        uint64_t ent = 0, hash = 0;
        uint32_t id = 0, st = 0, step = 0;
        if (!Rd((uintptr_t)ents + 8u * i, &ent, 8) || !ent || !Rd((uintptr_t)ent, &hash, 8) || !Rd((uintptr_t)ent + 8, &id, 4)) continue;
        if (hash != ENT_TCS_DEACTIVATE && hash != ENT_TCS_EGGS) continue;
        Rd((uintptr_t)objs + (uintptr_t)i * 0x1078u + 0x1018u, &st, 4);
        Rd((uintptr_t)net + (uintptr_t)i * 0x64u + 0x18u, &step, 4);
        const char* nm = hash == ENT_TCS_DEACTIVATE ? "Deactivate Termicide Tower" : "Destroy Mutated Eggs";
        if (lastId[i] != id) { lastId[i] = id; lastState[i] = 0xFFFFFFFFu; lastStep[i] = 0xFFFFFFFFu; dumped20[i] = 0; DumpTcsUnits(i, objs, nm, "at the start"); }
        if (!dumped20[i] && g_missionTick && GetTickCount64() - g_missionTick > 20000) { dumped20[i] = 1; DumpTcsUnits(i, objs, nm, "20 s in"); }
        if (st == lastState[i] && step == lastStep[i]) continue;
        logged++;
        hf->log(g_mod, "TCS objective %u (%s, id %#x): state %d -> %u, step %d -> %u (%llu ms into the mission)", i,
                nm, id, (int)lastState[i], st, (int)lastStep[i], step,
                (unsigned long long)(g_missionTick ? GetTickCount64() - g_missionTick : 0));
        if (lastState[i] != 0xFFFFFFFFu)
            for (uint32_t j = 0; j < n; j++)
            {
                uint64_t e2 = 0, h2 = 0;
                if (Rd((uintptr_t)ents + 8u * j, &e2, 8) && e2 && Rd((uintptr_t)e2, &h2, 8) && (h2 == ENT_TCS_DEACTIVATE || h2 == ENT_TCS_EGGS))
                    DumpTcsUnits(j, objs, h2 == ENT_TCS_DEACTIVATE ? "Deactivate Termicide Tower" : "Destroy Mutated Eggs", "after the change");
            }
        lastState[i] = st;
        lastStep[i] = step;
    }
}

/* The two Deactivate TCS objectives start closed (state 1) and, hidden while closed, show neither their map marker nor
 * the egg counter. Behaviours 385 (deactivate) and 386 (eggs) open their objective on event 0x6293C393 (OnLanded;
 * game.dll 0x49B505 / 0x49B5F5 -> 0x4D7FC0), which a mission on the ported stamp never gets. Each is opened once, with
 * the game's own call, the first time it is seen closed; after that the game alone runs them. */
static void OpenTcsObjectives(void)
{
    static int checked = 0;
    static ObjOpenFn open;
    static uint32_t tcsOpened[16];
    if (!checked)
    {
        checked = 1;
        if (hf->code_matches(g_game + RVA_OBJ_OPEN, OBJ_OPEN_BYTES)) open = (ObjOpenFn)(g_game + RVA_OBJ_OPEN);
        hf->log(g_mod, "objectives: TCS opening %s", open ? "ready (game.dll+0x4D7FC0)" : "off: game.dll+0x4D7FC0 not the reviewed code");
    }
    HfObjectiveManager* m = hf_global_ObjectiveManager(g_mod);
    uint32_t n = 0;
    uint64_t ents = 0, objs = 0;
    if (!open || !m || !Rd((uintptr_t)m + 0x24, &n, 4) || n == 0 || n > 16) return;
    if (!Rd((uintptr_t)m + 0x50, &ents, 8) || !ents || !Rd((uintptr_t)m + 0x60, &objs, 8) || !objs) return;
    for (uint32_t i = 0; i < n; i++)
    {
        uint64_t ent = 0, hash = 0;
        uint32_t id = 0, st = 0;
        if (!Rd((uintptr_t)ents + 8u * i, &ent, 8) || !ent || !Rd((uintptr_t)ent, &hash, 8) || !Rd((uintptr_t)ent + 8, &id, 4)) continue;
        if (hash != ENT_TCS_DEACTIVATE && hash != ENT_TCS_EGGS) continue;
        const char* name = hash == ENT_TCS_DEACTIVATE ? "Deactivate Termicide Tower" : "Destroy Mutated Eggs";
        Rd((uintptr_t)objs + (uintptr_t)i * 0x1078u + 0x1018u, &st, 4);
        if (hash == ENT_TCS_DEACTIVATE && g_missionId != id) { g_missionId = id; g_missionTick = GetTickCount64(); }
        if (tcsOpened[i] == id || (st != 0 && st != 1)) continue;
        tcsOpened[i] = id;
        if (st == 1)
        {
            open(NULL, id);
            uint32_t after = 0;
            Rd((uintptr_t)objs + (uintptr_t)i * 0x1078u + 0x1018u, &after, 4);
            hf->log(g_mod, "objective %u (%s, id %#x): closed at the mission start: opened by the mod (state 1 -> %u)", i, name, id, after);
        }
        else hf->log(g_mod, "objective %u (%s, id %#x): opened by the game itself", i, name, id);
    }
}

static float g_wait;

static void Tick(HfMod* mod, float dt, void* user)
{
    (void)mod; (void)user;
    if (g_game) WatchTcsObjectives(); /* every frame, so quick state flips are not missed */
    if (g_game) OpenTcsObjectives();
    g_wait += dt;
    if (g_wait < 2.0f) return;
    g_wait = 0.0f;
    if (!g_game && !FindGame()) return;
    HookGenerator();
    ReportNullEntities();
    /* The stamps' packages, held for the session. hf->load_package only takes catalogued packages or a data spec's
     * own, and these come from the map pack's patch, so the game's own RequestPackages is called (on this,
     * the game thread, as HellForge's load_package does) with the RefcountedPackageSystem; PackageHasLoaded says when
     * the engine has all of each. One reference, taken once, held for the session. */
    int resident = 0;
    HfFn_PackageHasLoaded hasLoaded = hf_fn_PackageHasLoaded(g_mod);
    if (!g_pkgRequested)
    {
        HfFn_RequestPackages request = hf_fn_RequestPackages(g_mod);
        HfPackageSystem* system = hf_global_PackageSystem(g_mod);
        if (request && system && system->map)
        {
            request(system, kDepBundles, (uint32_t)DEP_COUNT);
            g_pkgRequested = 1;
            hf->log(g_mod, "packages: requested the %u bundles the stamps' levels draw on", (unsigned)DEP_COUNT);
        }
        else if (!g_pkgWaitLogged)
        {
            g_pkgWaitLogged = 1;
            hf->log(g_mod, "packages: RequestPackages %s, package system %s: waiting", request ? "found" : "missing", system ? "found" : "missing");
        }
    }
    /* 1.0.22: the count dropped between missions (40 -> 33 -> 39 of 40 in the 1.0.21 test) and a TCS mission began with
     * one bundle not resident: its models drew as the engine's magenta "?" stand-in. A bundle that was resident and is
     * not any more is asked for again (one more reference), and each change is named. */
    static uint8_t wasResident[DEP_COUNT];
    static uint32_t rerequests;
    for (size_t p = 0; p < DEP_COUNT && g_pkgRequested; p++)
    {
        int st = hasLoaded && hasLoaded(kDepBundles[p]) ? HF_PACKAGE_RESIDENT : HF_PACKAGE_LOADING;
        if (st != HF_PACKAGE_RESIDENT && wasResident[p] == 1)
        {
            HfFn_RequestPackages request = hf_fn_RequestPackages(g_mod);
            HfPackageSystem* system = hf_global_PackageSystem(g_mod);
            if (request && system && system->map && rerequests < 400)
            {
                request(system, &kDepBundles[p], 1u);
                rerequests++;
                hf->log(g_mod, "packages: bundle %016llx is no longer resident: asked for again (#%u)", (unsigned long long)kDepBundles[p], rerequests);
            }
            wasResident[p] = 2; /* asked again; logged once until it is back */
        }
        if (st == HF_PACKAGE_RESIDENT && wasResident[p] != 1)
        {
            if (wasResident[p] == 2) hf->log(g_mod, "packages: bundle %016llx is resident again", (unsigned long long)kDepBundles[p]);
            wasResident[p] = 1;
        }
        g_pkgState[p] = st;
        if (st == HF_PACKAGE_RESIDENT) resident++;
    }
    if (g_pkgRequested && resident != g_pkgResidentLogged)
    {
        g_pkgResidentLogged = resident;
        char miss[400];
        size_t at = 0;
        miss[0] = 0;
        for (size_t p = 0; p < DEP_COUNT && at < sizeof miss - 20; p++)
            if (g_pkgState[p] != HF_PACKAGE_RESIDENT) at += (size_t)snprintf(miss + at, sizeof miss - at, " %016llx", (unsigned long long)kDepBundles[p]);
        hf->log(g_mod, "packages: %d of %u bundles resident%s%s%s", resident, (unsigned)DEP_COUNT, at ? " (not:" : "", miss, at ? ")" : "");
    }
}

HF_MOD_EXPORT int hellforge_mod_init(const HfApi* api, HfMod* mod)
{
    hf = api; g_mod = mod;
    if (hf->version < 16) return 1;
    if (strcmp(hf->build_id(), BUILD) != 0) { hf->log(mod, "game build %s is not " BUILD ": nothing is done", hf->build_id()); return 0; }
    hf->log(mod, "TCS Stamp Loader 1.0.0 (from local.darkfluid-port 1.3.2): TCS-A / TCS-B location items for every difficulty, "
                 "their collision circles (tcs_area.txt overrides), dependency bundles held, TCS objectives opened at the start, "
                 "three crash guards; generation and TCS lot measurements logged");
    if (!hf->on_game_thread(mod, Tick, NULL)) hf->log(mod, "no game-thread callback: nothing is done");
    return 0;
}
