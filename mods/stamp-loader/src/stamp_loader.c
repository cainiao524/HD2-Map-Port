/* Stamp Loader (local.stamp-loader): stamp registrations and footprints from a config file, for ported maps and custom
 * missions on any mission type.
 *
 * Nothing in the code names a mission or a stamp. Everything comes from stamps.txt in the mod folder, then every
 * every .txt in stamps.d\ in name order (a later block for the same stamp overrides an earlier one); see README.md. Per stamp:
 *   - add <template>: register a stamp that has no location item, as a copy of a registered stamp's item (its group,
 *     class and map type), with its own shape record;
 *   - registration fields of the new or existing items: difficulty levels, subregion, clearance, map type, raw u32/f32;
 *   - its footprint: collision circles and rectangles (the ground the generator flattens and keeps clear), either on
 *     this registration only ("shape item": a new shape record for its items) or on the stamp's shared record
 *     ("shape shared": every use of the stamp);
 * and globally: dependency bundles to hold resident, objective entities to open at the mission start.
 *
 * All edits are made in memory, on the first GenerateMissionStampList pass of the session, before any map is generated;
 * no game file is changed. The location item's bounding radius and centre (+0xD8..+0xE7) are never written: the generator
 * derives spacing from them, and a larger radius makes SpreadLocations fail forever.
 *
 * Also: guards for crashes seen with ported stamps (objective unit walk, script data of dead handles, world id free/stop,
 * NULL entity strings in the generator), and read-only generation logs: generator passes and restarts, and for stamps
 * with a footprint override the lot measurements ("tcs area active", "tcs measure", "tcs radii", "tcs retry",
 * "tcs positions"; names kept from the TCS port where they were first used).
 *
 * Extracted from the Dark Fluid & TCS port (local.darkfluid-port 1.3.2) via tcs-stamp-loader 1.0.0. Game build 25480438
 * only: on any other build it does nothing. Addresses from HellForge's native/mod-loader/difficulty.c, MDBE 0.4.7 game.h
 * for that build, and the port's own analysis. */
#include "hellforge_mod.h"
#include "hellforge_functions.h"
#include "hellforge_globals.h"

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define VERSION "2.0.0"
#define BUILD "25480438"
#define RVA_MISSIONS 0x3773420u
#define MISSION_ROWS 162u
#define MISSION_ROW 0x380u
#define LOCATION_ITEM 0x1C8u

static const HfApi* hf;
static HfMod* g_mod;
static uintptr_t g_game;

/* gen_prime_launch_icbm_01: always registered, and its two collision circles are known, so its shape record gives the
 * circle layout (stride, x / y / r offsets, flattening fields) for every circle written here. */
#define KEY_ICBM 0x413C46C846CA6482ull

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
 * takes the id's type index (its place in the 158-entry table at game.dll+0x2150030), then walks every item of every
 * location group and keeps the items whose stamp key has an entry in the stamp/objective hash map ([pass+0x38]: +0x18
 * buckets of 0x40 bytes, +0x20 their count, +0x48 the empty key; an entry is 32 type-index bytes, the key at +0x20,
 * record indices and counts from +0x28) listing that type index. A stamp therefore needs an objective entry (from a
 * stamp settings patch: the boot bundle's 9ba626afa44a3aa3.patch_0) and a location item (the game's, or one added here).
 * Main objectives, steps, side objectives and points of interest are not told apart in the registration: the mission
 * row's objective slots choose the types. */

/* ---- the config ---- */
typedef struct { float x, y, r; } Circle;
typedef struct { float cx, cy, hw, hd; } Rect; /* written as the game's 0x1C entry {cx, cy, hw, hd, 0.0f, 1.0f, u32 1} */
typedef struct { uint16_t off, size; uint8_t bytes[4]; } FieldEdit; /* a u32 / f32 written into the registration item */
#define MAX_STAMPS 64
#define MAX_EDITS 32
#define MAX_CIRCLES 64
#define MAX_RECTS 16
#define MAX_BUNDLES 256
#define MAX_OPEN 16
#define SHAPE_NONE 0
#define SHAPE_ITEM 1
#define SHAPE_SHARED 2
typedef struct
{
    uint64_t key, addFrom;      /* addFrom: template stamp for `add`, 0 = edit the stamp's existing items */
    char name[48];
    FieldEdit edits[MAX_EDITS];
    uint16_t zeroOff[8], zeroLen[8];
    int nEdits, nZero, shapeMode;
    Circle circles[MAX_CIRCLES];
    Rect rects[MAX_RECTS];
    int nCircles, nRects, circlesSet, rectsSet, circleBlock, rectBlock;
    char source[96];            /* "# tcs source:" of its circles file, for the logs */
    float extent[4], lots[2][4];/* circle bounds; "# tcs lot:" / "# tcs platform:" rectangles of its circles file */
    int nLots;
    int applied;                /* 1 done, -1 refused (logged) */
} StampCfg;
static StampCfg g_stamps[MAX_STAMPS];
static int g_stampCount;
static uint64_t g_bundles[MAX_BUNDLES];
static uint32_t g_bundleCount;
static struct { uint64_t entity; char name[48]; } g_open[MAX_OPEN];
static int g_openCount;
static int g_measure;           /* some stamp has a footprint override: lot measurements on */

static StampCfg* FindCfg(uint64_t key)
{
    for (int i = 0; i < g_stampCount; i++) if (g_stamps[i].key == key) return &g_stamps[i];
    return NULL;
}

static int ParseKey(const char* s, uint64_t* out)
{
    char* end = NULL;
    if (!s || !*s) return 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
    unsigned long long v = strtoull(s, &end, 16);
    if (end == s || (*end && *end != ' ' && *end != '\t' && *end != '\r' && *end != '\n' && *end != '#')) return 0;
    *out = (uint64_t)v;
    return 1;
}

static int ParseU32(const char* s, uint32_t* out)
{
    char* end = NULL;
    unsigned long v = strtoul(s, &end, 0); /* 0x.. hex, else decimal */
    if (end == s) return 0;
    *out = (uint32_t)v;
    return 1;
}

/* The registration item (0x1C8 bytes) may be edited anywhere but its shape pointer and key (+0x00..+0x0F, set by the
 * loader) and its bounding radius and centre (+0xD8..+0xE7: SpreadLocations spaces locations by them). */
static int EditAllowed(uint32_t off, uint32_t size)
{
    if (size == 0 || off + size > LOCATION_ITEM) return 0;
    if (off < 0x10) return 0;
    if (off < 0xE8 && off + size > 0xD8) return 0;
    return 1;
}

static void AddEdit(StampCfg* c, uint32_t off, const void* value, uint32_t size, const char* where)
{
    if (!EditAllowed(off, size)) { hf->log(g_mod, "config %s: field +%#x (%u bytes) is not editable: ignored", where, off, size); return; }
    for (int i = 0; i < c->nEdits; i++) /* a later value for the same field replaces the earlier one */
        if (c->edits[i].off == off && c->edits[i].size == size) { memcpy(c->edits[i].bytes, value, size); return; }
    if (c->nEdits >= MAX_EDITS) { hf->log(g_mod, "config %s: more than %d field edits for %s: ignored", where, MAX_EDITS, c->name); return; }
    FieldEdit* e = &c->edits[c->nEdits++];
    e->off = (uint16_t)off; e->size = (uint16_t)size;
    memcpy(e->bytes, value, size);
}

static void CircleExtent(StampCfg* c)
{
    if (c->nCircles <= 0) return;
    c->extent[0] = c->circles[0].x - c->circles[0].r; c->extent[1] = c->circles[0].y - c->circles[0].r;
    c->extent[2] = c->circles[0].x + c->circles[0].r; c->extent[3] = c->circles[0].y + c->circles[0].r;
    for (int i = 1; i < c->nCircles; i++)
    {
        const Circle* k = &c->circles[i];
        c->extent[0] = fminf(c->extent[0], k->x - k->r); c->extent[1] = fminf(c->extent[1], k->y - k->r);
        c->extent[2] = fmaxf(c->extent[2], k->x + k->r); c->extent[3] = fmaxf(c->extent[3], k->y + k->r);
    }
}

static int ParseCircle(const char* line, Circle* out)
{
    float x, y, r;
    if (sscanf(line, " circle %f %f %f", &x, &y, &r) != 3 || !isfinite(x) || !isfinite(y) || !isfinite(r) || r <= 0.0f || r >= 400.0f) return 0;
    out->x = x; out->y = y; out->r = r;
    return 1;
}

/* circles_file: "circle x y r" lines (make_tcs_area.py's format, tcs_area.txt). If the file is there and holds circles,
 * they replace the stamp's circles; if not, the circles given so far stay. */
static void LoadCirclesFile(StampCfg* c, const char* name, int block)
{
    char path[MAX_PATH];
    snprintf(path, sizeof path, "%s\\%s", hf->mod_folder(g_mod), name);
    FILE* f = fopen(path, "r");
    if (!f) { hf->log(g_mod, "config: %s: no %s, its circles stay as configured (%d)", c->name, name, c->nCircles); return; }
    Circle tmp[MAX_CIRCLES];
    float lots[2][4];
    int n = 0, nLots = 0;
    char line[256], source[96] = "";
    while (fgets(line, sizeof line, f))
    {
        float b[4];
        if (sscanf(line, " # tcs source: %95s", source) == 1) continue;
        if ((sscanf(line, " # tcs lot: %f %f %f %f", &b[0], &b[1], &b[2], &b[3]) == 4 ||
             sscanf(line, " # tcs platform: %f %f %f %f", &b[0], &b[1], &b[2], &b[3]) == 4) &&
            nLots < 2 && isfinite(b[0]) && isfinite(b[1]) && isfinite(b[2]) && isfinite(b[3]) && b[0] < b[2] && b[1] < b[3])
        {
            memcpy(lots[nLots++], b, sizeof b);
            continue;
        }
        if (n < MAX_CIRCLES && ParseCircle(line, &tmp[n])) n++;
    }
    fclose(f);
    if (n <= 0) { hf->log(g_mod, "config: %s: %s holds no circles, its circles stay as configured (%d)", c->name, path, c->nCircles); return; }
    memcpy(c->circles, tmp, sizeof tmp[0] * (size_t)n);
    c->nCircles = n; c->circlesSet = 1; c->circleBlock = block;
    memcpy(c->lots, lots, sizeof lots); c->nLots = nLots;
    snprintf(c->source, sizeof c->source, "%s", source[0] ? source : name);
    hf->log(g_mod, "config: %s: %d circles from %s", c->name, n, path);
}

static int g_block;

static void ParseFile(const char* path)
{
    FILE* f = fopen(path, "r");
    if (!f) return;
    hf->log(g_mod, "config: reading %s", path);
    StampCfg* c = NULL;
    char line[512], where[MAX_PATH + 16];
    int lineNo = 0;
    while (fgets(line, sizeof line, f))
    {
        lineNo++;
        snprintf(where, sizeof where, "%s:%d", path, lineNo);
        char* p = line;
        while (*p == ' ' || *p == '\t') p++;
        char* hash = strchr(p, '#');
        if (hash) *hash = 0;
        size_t len = strlen(p);
        while (len && (p[len - 1] == '\r' || p[len - 1] == '\n' || p[len - 1] == ' ' || p[len - 1] == '\t')) p[--len] = 0;
        if (!len) continue;
        char word[32] = {0};
        int used = 0;
        if (sscanf(p, "%31s%n", word, &used) != 1) continue;
        char* rest = p + used;
        while (*rest == ' ' || *rest == '\t') rest++;
        if (!strcmp(word, "stamp"))
        {
            uint64_t key;
            char keyText[40] = {0};
            int k2 = 0;
            if (sscanf(rest, "%39s%n", keyText, &k2) != 1 || !ParseKey(keyText, &key)) { hf->log(g_mod, "config %s: bad stamp key", where); c = NULL; continue; }
            c = FindCfg(key);
            if (!c)
            {
                if (g_stampCount >= MAX_STAMPS) { hf->log(g_mod, "config %s: more than %d stamps: ignored", where, MAX_STAMPS); continue; }
                c = &g_stamps[g_stampCount++];
                memset(c, 0, sizeof *c);
                c->key = key;
                c->circleBlock = c->rectBlock = -1;
            }
            const char* name = rest + k2;
            while (*name == ' ' || *name == '\t') name++;
            snprintf(c->name, sizeof c->name, "%s", *name ? name : keyText);
            g_block++;
            continue;
        }
        if (!strcmp(word, "bundle"))
        {
            char* s = rest;
            char tok[40];
            int n;
            while (sscanf(s, "%39s%n", tok, &n) == 1)
            {
                uint64_t b;
                s += n;
                if (!ParseKey(tok, &b)) { hf->log(g_mod, "config %s: bad bundle %s", where, tok); continue; }
                int have = 0;
                for (uint32_t i = 0; i < g_bundleCount; i++) if (g_bundles[i] == b) have = 1;
                if (!have && g_bundleCount < MAX_BUNDLES) g_bundles[g_bundleCount++] = b;
            }
            continue;
        }
        if (!strcmp(word, "open_objective"))
        {
            uint64_t e;
            char tok[40];
            int n = 0;
            if (sscanf(rest, "%39s%n", tok, &n) != 1 || !ParseKey(tok, &e)) { hf->log(g_mod, "config %s: bad objective entity", where); continue; }
            int i = 0;
            while (i < g_openCount && g_open[i].entity != e) i++;
            if (i == g_openCount && g_openCount < MAX_OPEN) g_openCount++;
            if (i < g_openCount)
            {
                const char* name = rest + n;
                while (*name == ' ' || *name == '\t') name++;
                g_open[i].entity = e;
                snprintf(g_open[i].name, sizeof g_open[i].name, "%s", *name ? name : tok);
            }
            continue;
        }
        if (!c) { hf->log(g_mod, "config %s: '%s' outside a stamp block: ignored", where, word); continue; }
        if (!strcmp(word, "add"))
        {
            if (!ParseKey(rest, &c->addFrom)) hf->log(g_mod, "config %s: bad template key", where);
        }
        else if (!strcmp(word, "edit")) c->addFrom = 0;
        else if (!strcmp(word, "levels") || !strcmp(word, "subregion") || !strcmp(word, "maptype") || !strcmp(word, "category") || !strcmp(word, "u32"))
        {
            uint32_t off = 0, v = 0;
            if (!strcmp(word, "u32"))
            {
                char a[24], b[24];
                if (sscanf(rest, "%23s %23s", a, b) != 2 || !ParseU32(a, &off) || !ParseU32(b, &v)) { hf->log(g_mod, "config %s: u32 <offset> <value>", where); continue; }
            }
            else
            {
                off = !strcmp(word, "levels") ? 0x60u : !strcmp(word, "subregion") ? 0x138u : !strcmp(word, "maptype") ? 0x190u : 0x110u;
                if (!ParseU32(rest, &v)) { hf->log(g_mod, "config %s: %s <value>", where, word); continue; }
            }
            AddEdit(c, off, &v, 4, where);
        }
        else if (!strcmp(word, "clearance") || !strcmp(word, "f32"))
        {
            uint32_t off = 0x148u;
            float v = 0.0f;
            char a[24];
            if (!strcmp(word, "f32") ? (sscanf(rest, "%23s %f", a, &v) != 2 || !ParseU32(a, &off)) : sscanf(rest, "%f", &v) != 1)
            {
                hf->log(g_mod, "config %s: %s", where, !strcmp(word, "f32") ? "f32 <offset> <value>" : "clearance <metres>"); continue;
            }
            AddEdit(c, off, &v, 4, where);
        }
        else if (!strcmp(word, "zero"))
        {
            char a[24], b[24];
            uint32_t off = 0, n = 0;
            if (sscanf(rest, "%23s %23s", a, b) != 2 || !ParseU32(a, &off) || !ParseU32(b, &n) || !EditAllowed(off, n) || c->nZero >= 8)
            {
                hf->log(g_mod, "config %s: zero <offset> <bytes> (an editable range; 8 per stamp)", where); continue;
            }
            c->zeroOff[c->nZero] = (uint16_t)off; c->zeroLen[c->nZero] = (uint16_t)n; c->nZero++;
        }
        else if (!strcmp(word, "shape"))
        {
            if (!strcmp(rest, "item")) c->shapeMode = SHAPE_ITEM;
            else if (!strcmp(rest, "shared")) c->shapeMode = SHAPE_SHARED;
            else if (!strcmp(rest, "keep")) c->shapeMode = SHAPE_NONE;
            else hf->log(g_mod, "config %s: shape item | shared | keep", where);
        }
        else if (!strcmp(word, "circle"))
        {
            Circle k;
            if (!ParseCircle(p, &k)) { hf->log(g_mod, "config %s: circle <x> <y> <r> (0 < r < 400)", where); continue; }
            if (c->circleBlock != g_block) { c->nCircles = 0; c->circleBlock = g_block; c->nLots = 0; c->source[0] = 0; }
            if (c->nCircles < MAX_CIRCLES) c->circles[c->nCircles++] = k;
            else hf->log(g_mod, "config %s: more than %d circles for %s: ignored", where, MAX_CIRCLES, c->name);
            c->circlesSet = 1;
        }
        else if (!strcmp(word, "rect"))
        {
            Rect r;
            if (sscanf(rest, "%f %f %f %f", &r.cx, &r.cy, &r.hw, &r.hd) != 4 || !isfinite(r.cx) || !isfinite(r.cy) ||
                !(r.hw > 0.0f && r.hw < 1024.0f) || !(r.hd > 0.0f && r.hd < 1024.0f))
            {
                hf->log(g_mod, "config %s: rect <cx> <cy> <half width> <half depth>", where); continue;
            }
            if (c->rectBlock != g_block) { c->nRects = 0; c->rectBlock = g_block; }
            if (c->nRects < MAX_RECTS) c->rects[c->nRects++] = r;
            else hf->log(g_mod, "config %s: more than %d rectangles for %s: ignored", where, MAX_RECTS, c->name);
            c->rectsSet = 1;
        }
        else if (!strcmp(word, "circles_file")) LoadCirclesFile(c, rest, g_block);
        else hf->log(g_mod, "config %s: unknown '%s': ignored", where, word);
    }
    fclose(f);
}

static int CompareNames(const void* a, const void* b) { return _stricmp((const char*)a, (const char*)b); }

static void ReadConfig(void)
{
    char path[MAX_PATH];
    const char* folder = hf->mod_folder(g_mod);
    snprintf(path, sizeof path, "%s\\stamps.txt", folder);
    ParseFile(path);
    /* stamps.d\ (every .txt), in name order: a map pack or a mission author adds a file instead of editing stamps.txt */
    static char names[64][MAX_PATH];
    int n = 0;
    WIN32_FIND_DATAA fd;
    snprintf(path, sizeof path, "%s\\stamps.d\\*.txt", folder);
    HANDLE h = FindFirstFileA(path, &fd);
    if (h != INVALID_HANDLE_VALUE)
    {
        do if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && n < 64) snprintf(names[n++], MAX_PATH, "%s", fd.cFileName);
        while (FindNextFileA(h, &fd));
        FindClose(h);
    }
    qsort(names, (size_t)n, sizeof names[0], CompareNames);
    for (int i = 0; i < n; i++)
    {
        snprintf(path, sizeof path, "%s\\stamps.d\\%s", folder, names[i]);
        ParseFile(path);
    }
    for (int i = 0; i < g_stampCount; i++)
    {
        StampCfg* c = &g_stamps[i];
        if ((c->circlesSet || c->rectsSet) && c->shapeMode == SHAPE_NONE) c->shapeMode = SHAPE_ITEM; /* a footprint implies a shape */
        if (c->addFrom && c->shapeMode == SHAPE_SHARED) { hf->log(g_mod, "config: %s is added: its shape is its own (item)", c->name); c->shapeMode = SHAPE_ITEM; }
        CircleExtent(c);
        if (c->shapeMode != SHAPE_NONE && c->nCircles > 0) g_measure = 1;
        char mode[40];
        if (c->addFrom) snprintf(mode, sizeof mode, "add from %016llx", (unsigned long long)c->addFrom);
        else snprintf(mode, sizeof mode, "edit");
        hf->log(g_mod, "config: stamp %016llx %s: %s, %d field edit(s), %d zeroed range(s), shape %s, %d circle(s), %d rectangle(s)",
                (unsigned long long)c->key, c->name, mode, c->nEdits, c->nZero,
                c->shapeMode == SHAPE_ITEM ? "item" : c->shapeMode == SHAPE_SHARED ? "shared" : "kept", c->circlesSet ? c->nCircles : -1,
                c->rectsSet ? c->nRects : -1);
        if (c->nCircles > 0 && c->shapeMode != SHAPE_NONE)
            hf->log(g_mod, "tcs area active: stamp=%s source=%s circles=%d extent xmin/ymin/xmax/ymax=(%.3f,%.3f,%.3f,%.3f) declared_rects=%d",
                    c->name, c->source[0] ? c->source : "config", c->nCircles, (double)c->extent[0], (double)c->extent[1],
                    (double)c->extent[2], (double)c->extent[3], c->nLots);
    }
    hf->log(g_mod, "config: %d stamp(s), %u bundle(s) to hold, %d objective(s) to open at the start", g_stampCount, g_bundleCount, g_openCount);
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

/* ---- the stamp/objective hash map ---- */
static uint64_t g_omBuckets, g_omEmpty;
static uint32_t g_omCount;

/* The entry holding key, or 0. Free buckets hold key 0 and the game's entries sit at (2 * key) % count, not key % count;
 * GenerateMissionStampList probes from key % count and stops only at the key or the empty marker (+0x48, ~0), so it
 * walks on through free buckets: this walks the whole table the same way. */
static uintptr_t OmFind(uint64_t key)
{
    if (!g_omBuckets || !g_omCount) return 0;
    for (uint32_t p = 0, i = (uint32_t)(key % g_omCount); p < g_omCount; p++, i = (i + 1 == g_omCount) ? 0 : i + 1)
    {
        uintptr_t e = (uintptr_t)g_omBuckets + 0x40 * (uintptr_t)i;
        uint64_t k = *(volatile const uint64_t*)(e + 0x20); /* the game's own heap, in this process */
        if (k == key) return e;
    }
    return 0;
}

/* ---- the generator hook ----
 * The stamp/objective map GenerateMissionStampList reads is the pass context's ([pass + 0x38], read at 0xF8E567). A
 * hook on GenerateMissionStampList (0xF8E530) applies the config on its first pass (before any stamp of the session is
 * chosen) and logs, on the first passes, whether each configured stamp has its objective entries. */
#define RVA_GEN_STAMP_LIST 0xF8E530u
#define GEN_STAMP_LIST_BYTES "48 89 54 24 10 48 89 4C 24 08 56 41 54 41 56 48 81 EC 00 01 00 00"
typedef void (*GenStampListFn)(void* rcx, void* rdx, void* pass);
static GenStampListFn g_genOriginal;
static volatile LONG g_genCalls;
static int g_applied, g_hookTried, g_pkgState[MAX_BUNDLES], g_pkgRequested, g_pkgWaitLogged, g_pkgResidentLogged = -1;

/* The location-group holder of the level this pass generates: pass+0x18 = lg, [lg+0x2D0] = holder. */
static uint64_t HolderOf(uintptr_t pass)
{
    uint64_t lg = 0, holder = 0;
    if (!pass || !Rd(pass + 0x18, &lg, 8) || !lg || !Rd((uintptr_t)lg + 0x2D0, &holder, 8)) return 0;
    return holder;
}
static void ApplyStamp(StampCfg* c);

static void ApplyConfig(uintptr_t pass)
{
    if (g_applied) return;
    g_applied = 1;
    ReadGroups(HolderOf(pass));
    if (!g_groupCount) { hf->log(g_mod, "apply: no location groups at this pass: nothing changed"); return; }
    int ok = 0;
    for (int i = 0; i < g_stampCount; i++)
    {
        ApplyStamp(&g_stamps[i]);
        if (g_stamps[i].applied == 1) ok++;
    }
    hf->log(g_mod, "apply: %d of %d configured stamp(s) applied (%u location groups)", ok, g_stampCount, g_groupCount);
}

/* Whether each configured stamp has its objective entries in this pass's map (from a stamp settings patch: the loader
 * does not make them up). Logged for the first three passes. */
static void CheckEntries(uintptr_t pass)
{
    LONG call = InterlockedIncrement(&g_genCalls);
    if (call > 3) return;
    uint64_t c = 0;
    if (!pass || !Rd(pass + 0x38, &c, 8) || !c || !Rd((uintptr_t)c + 0x18, &g_omBuckets, 8) || !Rd((uintptr_t)c + 0x20, &g_omCount, 4) ||
        !Rd((uintptr_t)c + 0x48, &g_omEmpty, 8) || !g_omBuckets || !g_omCount || g_omCount > (1u << 24))
    {
        hf->log(g_mod, "gen %ld: no stamp/objective map at pass %#llx (container %#llx)", call, (unsigned long long)pass, (unsigned long long)c);
        return;
    }
    int had = 0;
    for (int p = 0; p < g_stampCount; p++)
    {
        uintptr_t have = OmFind(g_stamps[p].key);
        if (!have)
        {
            hf->log(g_mod, "gen %ld: %s has no objective entry: no objective type can choose it (a stamp settings patch gives it one)", call, g_stamps[p].name);
            continue;
        }
        had++;
        uint8_t types[4] = {0};
        uint32_t r[6] = {0};
        Rd(have, types, 4); Rd(have + 0x28, r, sizeof r);
        hf->log(g_mod, "gen %ld: %s: types %u %u, records %u+%u, names %u+%u", call, g_stamps[p].name, types[0], types[1], r[0], r[1], r[4], r[5]);
    }
    hf->log(g_mod, "gen %ld: stamp/objective map %#llx (%u buckets): %d of %d configured stamps have entries", call,
            (unsigned long long)g_omBuckets, g_omCount, had, g_stampCount);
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
        hf->log(g_mod, "    objective %u id %08x: stamps start/count %u/%u (30-layout) or %u/%u (game layout)", i, id, sa, ca, sb, cb);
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
    if (g_measure && ctx)
    {
        if (Rd((uintptr_t)ctx + 0x18, &level, 8) && level && Rd((uintptr_t)level + 0xF954, &retryBefore, 4)) readable |= 1;
        if (Rd((uintptr_t)ctx + 0x58, &generator, 8) && generator && Rd((uintptr_t)generator + 0x19B0EA, &failedBefore, 1)) readable |= 2;
    }
    g_restartOriginal(entry, ctx);
    if (g_measure)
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
    ApplyConfig((uintptr_t)pass);
    CheckEntries((uintptr_t)pass);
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
            !Rd((uintptr_t)item + 8, &key, 8)) continue;
        const StampCfg* cfg = FindCfg(key);
        if (!cfg || cfg->shapeMode == SHAPE_NONE || cfg->nCircles <= 0) continue;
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
        for (int rectIndex = 0; rectIndex <= cfg->nLots; rectIndex++)
        {
            const float* bounds = rectIndex == cfg->nLots ? cfg->extent : cfg->lots[rectIndex];
            const char* label = rectIndex == cfg->nLots ? "circle_aabb" : rectIndex == 0 ? "lot" : "platform";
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
        for (int circleIndex = 0; circleIndex < cfg->nCircles; circleIndex++)
        {
            const Circle* circle = &cfg->circles[circleIndex];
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
    if (!g_measure || (generation == lastGeneration && before->level == lastLevel && before->retry == lastRetry)) return;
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

/* ---- shape records ----
 * A location item's +0x00 points at its stamp's shape record (the stamp key 8 bytes before it; records live in
 * generated_stamp_settings, shared by every item of the stamp): a header of {pointer, count} pairs, +0x00 the collision
 * circles (the ground they flatten and keep clear), +0x10 the rectangles (0x1C each: {cx, cy, half width, half depth,
 * 0.0f, 1.0f, u32 1}), +0x20 entry points, +0x30 splines, +0x40 extensions, +0x50 proxies (invisible collision units),
 * then +0x60 1, +0x68.. the sub-level list and five more lists to +0xD0.
 *   - shape item: a new record (a copy of the stamp's own header, or for an added stamp of the template's, with the given
 *     circles / rectangles) and the stamp's items pointed at it: only these registrations change.
 *   - shape shared: the given circles / rectangles written into the stamp's own record: every use of the stamp changes
 *     (the way local.city-stamp-lot enlarges the city cannon lots, there by a memory scan, here through the item).
 * An added stamp's record is the template's with every other array and the sub-level list emptied: kept, the template's
 * proxies stood as invisible walls and its sub-level (the ICBM's b96fe7bf...) was placed too, with packages the mission
 * never loads (purple ground). Not emptied: +0x60 and +0x70 (rotation types; emptied, no stamp could be placed). */
#define SHAPE_HEADER 0xD8u /* the whole record (the file's 0xE0 entry less its key) */
#define RECT_SIZE 0x1Cu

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

/* The circle layout, from the ICBM's record (its two circles are known from generated_stamp_settings). */
static int g_layout, g_stride, g_x0, g_y0, g_r0;
static uint8_t g_circleTpl[0x80];

static int CircleLayout(void)
{
    if (g_layout) return g_layout > 0;
    g_layout = -1;
    uint8_t item[LOCATION_ITEM], head[SHAPE_HEADER];
    uint64_t shape = 0, circles = 0, n = 0;
    if (!FindItem(KEY_ICBM, item)) { hf->log(g_mod, "shape: the ICBM stamp has no location item: no circle layout"); return 0; }
    memcpy(&shape, item, 8);
    if (!shape || !Rd((uintptr_t)shape, head, sizeof head)) return 0;
    memcpy(&circles, head, 8); memcpy(&n, head + 8, 8);
    if (!circles || n != 2 || !Rd((uintptr_t)circles, g_circleTpl, sizeof g_circleTpl)) { hf->log(g_mod, "shape: the ICBM has %llu circles, not 2", (unsigned long long)n); return 0; }
    int x0 = FindFloat(g_circleTpl, sizeof g_circleTpl, 3.69027901f, 0), y0 = FindFloat(g_circleTpl, sizeof g_circleTpl, -5.00320387f, 0);
    int r0 = FindFloat(g_circleTpl, sizeof g_circleTpl, 39.1407433f, 0), x1 = FindFloat(g_circleTpl, sizeof g_circleTpl, -15.1819553f, 4);
    if (x0 != 0 || y0 < 0 || r0 < 0 || x1 <= 0) { hf->log(g_mod, "shape: circle layout not recognised (x %d y %d r %d next %d)", x0, y0, r0, x1); return 0; }
    g_stride = x1; g_x0 = x0; g_y0 = y0; g_r0 = r0;
    g_layout = 1;
    return 1;
}

static uint64_t NewCircles(const StampCfg* c)
{
    uint8_t* arr = VirtualAlloc(NULL, (size_t)c->nCircles * (size_t)g_stride + 16, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!arr) return 0;
    for (int i = 0; i < c->nCircles; i++)
    {
        uint8_t* e = arr + (size_t)i * (size_t)g_stride;
        memcpy(e, g_circleTpl, (size_t)g_stride); /* the template circle: its flattening fields */
        memcpy(e + g_x0, &c->circles[i].x, 4); memcpy(e + g_y0, &c->circles[i].y, 4); memcpy(e + g_r0, &c->circles[i].r, 4);
    }
    return (uint64_t)(uintptr_t)arr;
}

static uint64_t NewRects(const StampCfg* c)
{
    uint8_t* arr = VirtualAlloc(NULL, (size_t)c->nRects * RECT_SIZE + 16, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!arr) return 0;
    for (int i = 0; i < c->nRects; i++)
    {
        float v[6] = {c->rects[i].cx, c->rects[i].cy, c->rects[i].hw, c->rects[i].hd, 0.0f, 1.0f};
        uint32_t one = 1;
        memcpy(arr + (size_t)i * RECT_SIZE, v, sizeof v); memcpy(arr + (size_t)i * RECT_SIZE + 0x18, &one, 4);
    }
    return (uint64_t)(uintptr_t)arr;
}

/* A new record from the header at `base` with the config's circles / rectangles; `added`: the template's other arrays
 * and sub-levels emptied (see above). 0 on failure. */
static uint64_t MakeShape(StampCfg* c, uint64_t base, int added)
{
    uint8_t head[SHAPE_HEADER];
    if (!base || !Rd((uintptr_t)base, head, sizeof head)) { hf->log(g_mod, "shape: %s: its base record %#llx is unreadable", c->name, (unsigned long long)base); return 0; }
    if (c->nCircles > 0 && !CircleLayout()) return 0;
    uint8_t* block = VirtualAlloc(NULL, 8 + SHAPE_HEADER, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!block) return 0;
    memcpy(block, &c->key, 8);
    uint8_t* h = block + 8;
    memcpy(h, head, SHAPE_HEADER);
    char cleared[160] = {0};
    size_t cl = 0;
    if (added)
    {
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
        memset(h + 0x68, 0, 0x18);
        memset(h + 0x80, 0, 0x50);
        memset(h + 0xD0, 0, 8);
    }
    if (c->circlesSet)
    {
        uint64_t a = c->nCircles ? NewCircles(c) : 0, n = (uint64_t)c->nCircles;
        if (c->nCircles && !a) return 0;
        memcpy(h, &a, 8); memcpy(h + 8, &n, 8);
    }
    if (c->rectsSet)
    {
        uint64_t a = c->nRects ? NewRects(c) : 0, n = (uint64_t)c->nRects;
        if (c->nRects && !a) return 0;
        memcpy(h + 0x10, &a, 8); memcpy(h + 0x18, &n, 8);
    }
    uint64_t nc = 0, nr = 0;
    memcpy(&nc, h + 8, 8); memcpy(&nr, h + 0x18, 8);
    hf->log(g_mod, "shape: %s: new record %p from %#llx: %llu circle(s) (stride %d), %llu rectangle(s), cleared%s", c->name, (void*)h,
            (unsigned long long)base, (unsigned long long)nc, g_stride, (unsigned long long)nr, cl ? cleared : " nothing");
    return (uint64_t)(uintptr_t)h;
}

/* shape shared: the stamp's own record gets the config's arrays. Each {pointer, count} is written so that a reader sees
 * the old pair or one whose count fits its array (growing: pointer first; shrinking: count first). */
static int WriteShared(StampCfg* c, uint64_t record)
{
    uint8_t head[0x20];
    if (!record || !Rd((uintptr_t)record, head, sizeof head)) return 0;
    if (c->nCircles > 0 && !CircleLayout()) return 0;
    for (int k = 0; k < 2; k++)
    {
        int set = k == 0 ? c->circlesSet : c->rectsSet;
        if (!set) continue;
        int n = k == 0 ? c->nCircles : c->nRects;
        uint64_t ptr = n ? (k == 0 ? NewCircles(c) : NewRects(c)) : 0, cnt = (uint64_t)n, oldCnt = 0;
        if (n && !ptr) return 0;
        memcpy(&oldCnt, head + 0x10 * k + 8, 8);
        uintptr_t at = (uintptr_t)record + 0x10u * (uintptr_t)k;
        int ok = cnt >= oldCnt ? (hf->write(at, &ptr, 8) == 0 && hf->write(at + 8, &cnt, 8) == 0)
                               : (hf->write(at + 8, &cnt, 8) == 0 && hf->write(at, &ptr, 8) == 0);
        hf->log(g_mod, "shape: %s: shared record %#llx %s: %llu -> %llu%s", c->name, (unsigned long long)record, k == 0 ? "circles" : "rectangles",
                (unsigned long long)oldCnt, (unsigned long long)cnt, ok ? "" : ": write refused");
        if (!ok) return 0;
    }
    return 1;
}

static void EditItem(const StampCfg* c, uint8_t* item)
{
    for (int i = 0; i < c->nEdits; i++) memcpy(item + c->edits[i].off, c->edits[i].bytes, c->edits[i].size);
    for (int i = 0; i < c->nZero; i++) memset(item + c->zeroOff[i], 0, c->zeroLen[i]);
}

/* Appends a copy of the template's item, with the stamp's key, own shape and field edits, to the template's group. */
static void AddStamp(StampCfg* c)
{
    uint8_t tpl[LOCATION_ITEM];
    Group* group = FindItem(c->addFrom, tpl);
    if (!group) { hf->log(g_mod, "add: %s: the template %016llx has no location item: not added", c->name, (unsigned long long)c->addFrom); c->applied = -1; return; }
    float tr[4];
    uint32_t level = 0, flags = 0;
    memcpy(tr, tpl + 0xD8, sizeof tr); memcpy(&level, tpl + 0x60, 4); memcpy(&flags, tpl + 0xE8, 4);
    hf->log(g_mod, "add: %s: template %016llx in set %08x group %08x (%u items): radius %.1f centre %.1f,%.1f radius %.1f, level word %08x, flags %08x",
            c->name, (unsigned long long)c->addFrom, group->set, group->id, group->n, (double)tr[0], (double)tr[1], (double)tr[2], (double)tr[3], level, flags);
    if (!c->circlesSet && !c->rectsSet) hf->log(g_mod, "add: %s: no circles or rectangles given: it keeps the template's footprint", c->name);
    uint8_t item[LOCATION_ITEM];
    memcpy(item, tpl, sizeof item);
    memcpy(item + 8, &c->key, 8);
    uint64_t tplShape = 0;
    memcpy(&tplShape, tpl, 8);
    uint64_t own = MakeShape(c, tplShape, 1);
    if (own) memcpy(item, &own, 8);
    else hf->log(g_mod, "add: %s: no shape record of its own: it keeps the template's", c->name);
    EditItem(c, item);
    uint32_t n = group->n;
    uint8_t* fresh = VirtualAlloc(NULL, (size_t)(n + 1) * LOCATION_ITEM, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!fresh || !Rd((uintptr_t)group->list, fresh, (size_t)n * LOCATION_ITEM)) { if (fresh) VirtualFree(fresh, 0, MEM_RELEASE); c->applied = -1; return; }
    memcpy(fresh + (size_t)n * LOCATION_ITEM, item, LOCATION_ITEM);
    uint64_t list = (uint64_t)(uintptr_t)fresh;
    uint32_t count = n + 1;
    /* the list first, then the larger count: a reader sees the old count, or the new list with it */
    if (hf->write(group->at + 8, &list, 8) != 0 || hf->write(group->at + 0x10, &count, 4) != 0)
    {
        hf->log(g_mod, "add: %s: refused", c->name);
        c->applied = -1;
        return;
    }
    group->list = list;
    group->n = count;
    uint32_t levels = 0;
    float clearance = 0.0f;
    memcpy(&levels, item + 0x60, 4); memcpy(&clearance, item + 0x148, 4);
    hf->log(g_mod, "add: %s placed in group %08x (radius %.1f kept, level word %08x, subregion clearance %.1f)", c->name, group->id,
            (double)tr[0], levels, (double)clearance);
    c->applied = 1;
}

/* Field edits and the footprint on every existing item of the stamp. */
static void EditStamp(StampCfg* c)
{
    uint64_t newShape = 0, shared = 0;
    int items = 0, refused = 0;
    for (uint32_t g = 0; g < g_groupCount; g++)
        for (uint32_t i = 0; i < g_groups[g].n && g_groups[g].list; i++)
        {
            uintptr_t at = (uintptr_t)g_groups[g].list + (uintptr_t)i * LOCATION_ITEM;
            uint8_t item[LOCATION_ITEM], edited[LOCATION_ITEM];
            uint64_t k = 0, shape = 0;
            if (!Rd(at, item, sizeof item)) continue;
            memcpy(&k, item + 8, 8);
            if (k != c->key) continue;
            items++;
            memcpy(&shape, item, 8);
            memcpy(edited, item, sizeof edited);
            EditItem(c, edited);
            for (uint32_t o = 0x10; o < LOCATION_ITEM; o += 4) /* only the bytes that change */
                if (memcmp(edited + o, item + o, 4) && hf->write(at + o, edited + o, 4) != 0) refused++;
            if (c->shapeMode == SHAPE_ITEM)
            {
                if (!newShape) newShape = MakeShape(c, shape, 0);
                if (newShape && hf->write(at, &newShape, 8) != 0) refused++;
            }
            else if (c->shapeMode == SHAPE_SHARED && shape != shared)
            {
                if (!WriteShared(c, shape)) refused++;
                shared = shape;
            }
            hf->log(g_mod, "edit: %s: item in set %08x group %08x edited", c->name, g_groups[g].set, g_groups[g].id);
        }
    if (!items) hf->log(g_mod, "edit: %s has no location item: nothing changed (use 'add <template>' to register it)", c->name);
    c->applied = items && !refused ? 1 : -1;
    if (refused) hf->log(g_mod, "edit: %s: %d write(s) refused", c->name, refused);
}

static void ApplyStamp(StampCfg* c)
{
    if (c->addFrom && !FindItem(c->key, NULL)) AddStamp(c);
    else
    {
        if (c->addFrom) hf->log(g_mod, "add: %s is already registered: its items are edited instead", c->name);
        EditStamp(c);
    }
}
/* ---- objectives to open at the start (config: open_objective <entity> [name]) ----
 * An objective's state is [ObjectiveManager+0x60] + i * 0x1078 + 0x1018, copied from the replicated record [+0x68] +
 * i * 0x64 + 0x20: 0 open, 1 not yet open (start_inactive), 2/3 over. 0x4D7FC0(_, id) -> 0x5D80F0 opens one (1 -> 0);
 * id is the objective's entity id ([+0x50][i] + 8), its entity hash at [+0x50][i] + 0.
 * Only for objectives whose opening event never reaches a ported stamp: the Deactivate TCS objectives (behaviours 385 and
 * 386) open on OnLanded (0x6293C393; game.dll 0x49B505 / 0x49B5F5 -> 0x4D7FC0), which a mission on the ported stamp never
 * gets. Each listed objective is opened once, with the game's own call, the first time it is seen closed; after that the
 * game alone runs it. Their state changes and units are logged. */
#define RVA_OBJ_OPEN 0x4D7FC0u
#define OBJ_OPEN_BYTES "48 83 EC 28 3B 15"
typedef void (*ObjOpenFn)(void* unused, uint32_t id);

static const char* OpenName(uint64_t hash)
{
    for (int i = 0; i < g_openCount; i++) if (g_open[i].entity == hash) return g_open[i].name;
    return NULL;
}

/* An objective's own units (record +8 count, unit handles at +0x10 + 16 * k), by resource (top 16 bits), when the
 * mission's objectives appear, 20 s in, and whenever a listed objective changes. 0x4D7C00 (which objective a behaviour's
 * entity belongs to) takes the first objective whose record lists the entity's unit. */
static void DumpObjectiveUnits(uint32_t i, uint64_t objs, const char* name, const char* why)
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
    hf->log(g_mod, "objective %u (%s) units, %s: %u (handle:resource top 16 bits)%s", i, name, why, count, line);
}

/* Every frame: the listed objectives' state and step (replicated record [+0x68] + i * 0x64 + 0x18), each change logged. */
static void WatchObjectives(void)
{
    static uint32_t lastId[16], lastState[16], lastStep[16];
    static ULONGLONG dumped20[16];
    static LONG logged;
    if (!g_openCount || logged > 600) return;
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
        const char* nm = OpenName(hash);
        if (!nm) continue;
        Rd((uintptr_t)objs + (uintptr_t)i * 0x1078u + 0x1018u, &st, 4);
        Rd((uintptr_t)net + (uintptr_t)i * 0x64u + 0x18u, &step, 4);
        if (lastId[i] != id) { lastId[i] = id; lastState[i] = 0xFFFFFFFFu; lastStep[i] = 0xFFFFFFFFu; dumped20[i] = 0; DumpObjectiveUnits(i, objs, nm, "at the start"); }
        if (!dumped20[i] && g_missionTick && GetTickCount64() - g_missionTick > 20000) { dumped20[i] = 1; DumpObjectiveUnits(i, objs, nm, "20 s in"); }
        if (st == lastState[i] && step == lastStep[i]) continue;
        logged++;
        hf->log(g_mod, "objective %u (%s, id %#x): state %d -> %u, step %d -> %u (%llu ms into the mission)", i,
                nm, id, (int)lastState[i], st, (int)lastStep[i], step,
                (unsigned long long)(g_missionTick ? GetTickCount64() - g_missionTick : 0));
        if (lastState[i] != 0xFFFFFFFFu)
            for (uint32_t j = 0; j < n; j++)
            {
                uint64_t e2 = 0, h2 = 0;
                const char* n2;
                if (Rd((uintptr_t)ents + 8u * j, &e2, 8) && e2 && Rd((uintptr_t)e2, &h2, 8) && (n2 = OpenName(h2)) != NULL)
                    DumpObjectiveUnits(j, objs, n2, "after the change");
            }
        lastState[i] = st;
        lastStep[i] = step;
    }
}

static void OpenObjectives(void)
{
    static int checked = 0;
    static ObjOpenFn open;
    static uint32_t opened[16];
    if (!g_openCount) return;
    if (!checked)
    {
        checked = 1;
        if (hf->code_matches(g_game + RVA_OBJ_OPEN, OBJ_OPEN_BYTES)) open = (ObjOpenFn)(g_game + RVA_OBJ_OPEN);
        hf->log(g_mod, "objectives: opening %s", open ? "ready (game.dll+0x4D7FC0)" : "off: game.dll+0x4D7FC0 not the reviewed code");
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
        const char* name = OpenName(hash);
        if (!name) continue;
        Rd((uintptr_t)objs + (uintptr_t)i * 0x1078u + 0x1018u, &st, 4);
        if (hash == g_open[0].entity && g_missionId != id) { g_missionId = id; g_missionTick = GetTickCount64(); } /* the first listed objective marks the mission */
        if (opened[i] == id || (st != 0 && st != 1)) continue;
        opened[i] = id;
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
    if (g_game) WatchObjectives(); /* every frame, so quick state flips are not missed */
    if (g_game) OpenObjectives();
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
    if (!g_pkgRequested && g_bundleCount)
    {
        HfFn_RequestPackages request = hf_fn_RequestPackages(g_mod);
        HfPackageSystem* system = hf_global_PackageSystem(g_mod);
        if (request && system && system->map)
        {
            request(system, g_bundles, g_bundleCount);
            g_pkgRequested = 1;
            hf->log(g_mod, "packages: requested the %u bundles the stamps' levels draw on", (unsigned)g_bundleCount);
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
    static uint8_t wasResident[MAX_BUNDLES];
    static uint32_t rerequests;
    for (size_t p = 0; p < g_bundleCount && g_pkgRequested; p++)
    {
        int st = hasLoaded && hasLoaded(g_bundles[p]) ? HF_PACKAGE_RESIDENT : HF_PACKAGE_LOADING;
        if (st != HF_PACKAGE_RESIDENT && wasResident[p] == 1)
        {
            HfFn_RequestPackages request = hf_fn_RequestPackages(g_mod);
            HfPackageSystem* system = hf_global_PackageSystem(g_mod);
            if (request && system && system->map && rerequests < 400)
            {
                request(system, &g_bundles[p], 1u);
                rerequests++;
                hf->log(g_mod, "packages: bundle %016llx is no longer resident: asked for again (#%u)", (unsigned long long)g_bundles[p], rerequests);
            }
            wasResident[p] = 2; /* asked again; logged once until it is back */
        }
        if (st == HF_PACKAGE_RESIDENT && wasResident[p] != 1)
        {
            if (wasResident[p] == 2) hf->log(g_mod, "packages: bundle %016llx is resident again", (unsigned long long)g_bundles[p]);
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
        for (size_t p = 0; p < g_bundleCount && at < sizeof miss - 20; p++)
            if (g_pkgState[p] != HF_PACKAGE_RESIDENT) at += (size_t)snprintf(miss + at, sizeof miss - at, " %016llx", (unsigned long long)g_bundles[p]);
        hf->log(g_mod, "packages: %d of %u bundles resident%s%s%s", resident, (unsigned)g_bundleCount, at ? " (not:" : "", miss, at ? ")" : "");
    }
}

HF_MOD_EXPORT int hellforge_mod_init(const HfApi* api, HfMod* mod)
{
    hf = api; g_mod = mod;
    if (hf->version < 16) return 1;
    if (strcmp(hf->build_id(), BUILD) != 0) { hf->log(mod, "game build %s is not " BUILD ": nothing is done", hf->build_id()); return 0; }
    hf->log(mod, "Stamp Loader " VERSION " (from local.darkfluid-port 1.3.2 via tcs-stamp-loader 1.0.0): stamp registrations and "
                 "footprints from stamps.txt / stamps.d, applied on the first map generation; bundles held, listed objectives opened "
                 "at the start, crash guards, generation logs");
    ReadConfig();
    if (!hf->on_game_thread(mod, Tick, NULL)) hf->log(mod, "no game-thread callback: nothing is done");
    return 0;
}
