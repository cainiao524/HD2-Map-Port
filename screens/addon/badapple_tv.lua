-- HD2-Addon: mods/local/badapple_tv
-- BadApple TV (experiment, build 25480438): throw an SOS Beacon in a mission and a 16 x 9 m video screen stands over
-- it, playing content/videos/stratagems/tank (which this pack replaces with Bad Apple!!), readable from both sides. A
-- later SOS Beacon moves it; leaving the mission drops it.
--
-- Needs Bingus Shared Loader (it runs this addon) and HellForge (its Lua bridge in hellforge_modloader.dll gives the
-- beacon event and loads the video's package). Logs: BadAppleTV.log in the Bingus log folder and HellForge's
-- mod-lua.badapple-tv.log. Each engine call is logged BEFORE it runs, so after a crash the last line names it: the
-- engine bindings check no arguments (HD2Runtime's notes), and World.create_video_player, World.create_world_gui and
-- Gui.video_3d are used here with Stingray's documented signatures, unproven in this game.
--
-- HellForge's event queue is one queue for every Lua mod: HD2Runtime polls it too, so with HD2Runtime enabled either
-- one may miss events.
if rawget(_G, 'BadAppleTV') then return end

local pcall, type, tostring, rawget, rawset, select, pairs = pcall, type, tostring, rawget, rawset, select, pairs
local unpack = unpack or table.unpack

local VIDEO = 'content/videos/stratagems/tank'           -- bk2 789381eb85799a1c, replaced by Bad Apple!!
local PACKAGE_HI, PACKAGE_LO = 0xe4d793e6, 0x0c63aa56    -- packages/generated/videos/videos_stratagems
local MATERIAL = 'content/ui/shared/material/ui_video'    -- in packages/boot: always loaded
local TRIGGER = {[145] = 'SOS Beacon'}                    -- HF_STRATAGEM_SOSBEACON (hellforge_content.h)
local WIDTH, HEIGHT, LIFT = 16, 9, 1.5                    -- metres; the bottom edge LIFT m over the beacon
local ON_MISSION_END, ON_STRATAGEM = 3, 7                 -- HF_ON_... (hellforge_mod.h)
local PACKAGE_LOADING, PACKAGE_RESIDENT = 1, 2
local WAIT_TICKS = 3600                                   -- give up finding HellForge after about a minute

local S -- the engine API (stingray), set once HellForge's bridge is found
local state = {version = '0.1.0', status = 'WAITING', ticks = 0}
rawset(_G, 'BadAppleTV', state)

local loader = rawget(_G, 'CowboyBingusModLoader')
local log_file
if loader and type(loader.open_log) == 'function' then
    pcall(function() log_file = loader.open_log('BadAppleTV.log') end)
end
local hf -- the bridge: functions and the mod handle
local function note(message)
    state.status = message
    if log_file then pcall(function() log_file:write(message .. '\n'); log_file:flush() end) end
    if hf and hf.log then pcall(hf.log, hf.mod, message) end
end

-- ---------------------------------------------------------------------------------------------- HellForge bridge --
local ffi
local function bind_bridge()
    ffi = require('ffi')
    if not pcall(ffi.typeof, 'badapple_tv_event') then
        ffi.cdef [[
            typedef struct badapple_tv_event { uint8_t data[128]; } badapple_tv_event;
            void *badapple_tv_GetModuleHandleA(const char *name) __asm__("GetModuleHandleA");
            void *badapple_tv_GetProcAddress(void *module, const char *name) __asm__("GetProcAddress");
        ]]
    end
    local kernel32 = ffi.load('kernel32')
    local module = kernel32.badapple_tv_GetModuleHandleA('hellforge_modloader.dll')
    if module == nil then return nil end
    local function fn(name, signature)
        local address = kernel32.badapple_tv_GetProcAddress(module, 'hellforge_lua_' .. name)
        if address == nil then error('hellforge_modloader.dll has no hellforge_lua_' .. name .. ' (older HellForge?)', 0) end
        return ffi.cast(signature, address)
    end
    local b = {
        mod = fn('mod', 'void *(*)(const char *)'),
        listen = fn('listen', 'int (*)(void *, uint32_t)'),
        poll = fn('poll', 'int (*)(badapple_tv_event *, int, uint32_t *)'),
        load_package = fn('load_package', 'int (*)(void *, uint64_t)'),
        log = fn('log', 'void (*)(void *, const char *)'),
        last = fn('last', 'const char *(*)(void *)'),
    }
    b.mod = b.mod('badapple-tv')
    if b.mod == nil then error('hellforge_lua_mod refused badapple-tv', 0) end
    b.events = ffi.new('badapple_tv_event[16]')
    b.dropped = ffi.new('uint32_t[1]')
    b.package = ffi.new('uint64_t', PACKAGE_HI) * 0x100000000 + PACKAGE_LO
    return b
end

local function last_reason()
    local ok, text = pcall(function() local p = hf.last(hf.mod); return p ~= nil and ffi.string(p) or '' end)
    return ok and text or ''
end

-- ------------------------------------------------------------------------------------------------------ engine --
local function engine_report()
    local lines = {}
    for _, t in ipairs({'VideoPlayer', 'World', 'Gui'}) do
        local tab = S and S[t]
        if type(tab) == 'table' then
            local names = {}
            for k in pairs(tab) do
                if type(k) == 'string' and (t == 'VideoPlayer' or k:find('video') or k:find('world_gui')) then
                    names[#names + 1] = k
                end
            end
            table.sort(names)
            lines[#lines + 1] = t .. ': ' .. table.concat(names, ' ')
        else
            lines[#lines + 1] = t .. ': missing'
        end
    end
    return table.concat(lines, ' | ')
end

local screen    -- {world, player, gui, ids}
local pending   -- {x, y, z} of the beacon waiting for the package

local function drop(why)
    if screen then note('screen dropped (' .. why .. ')') end
    screen = nil
end

local function remove_screen()
    if not screen then return end
    local s = screen
    screen = nil
    if S.Application.main_world() ~= s.world then note('screen dropped (world changed)'); return end
    note('removing the screen')
    for _, id in ipairs(s.ids) do S.Gui.destroy_video_3d(s.gui, id) end
    S.World.destroy_gui(s.world, s.gui)
    S.World.destroy_video_player(s.world, s.player)
end

local function make_screen(x, y, z)
    remove_screen()
    local world = S.Application.main_world()
    if world == nil then note('no main world'); return end
    note(('create_video_player(%s, loop) for a screen at (%.1f, %.1f, %.1f)'):format(VIDEO, x, y, z))
    local player = S.World.create_video_player(world, VIDEO, true)
    if player == nil then note('create_video_player returned nil'); return end
    note('create_world_gui(identity, 1, 1)')
    local gui = S.World.create_world_gui(world, S.Matrix4x4.identity(), 1, 1)
    if gui == nil then note('create_world_gui returned nil'); S.World.destroy_video_player(world, player); return end
    local ids = {}
    -- two quads back to back, so the picture reads the right way from either side; the GUI plane is local x (right),
    -- z (up), facing local -y
    for i, angle in ipairs({0, math.pi}) do
        local rotation = S.Quaternion.axis_angle(S.Vector3(0, 0, 1), angle)
        local tm = S.Matrix4x4.from_quaternion_position(rotation, S.Vector3(x, y, z))
        note(('Gui.video_3d(%s, side %d, %g x %g m)'):format(MATERIAL, i, WIDTH, HEIGHT))
        ids[#ids + 1] = S.Gui.video_3d(gui, MATERIAL, player, tm, S.Vector3(-WIDTH / 2, 0, LIFT), 0,
            S.Vector2(WIDTH, HEIGHT))
    end
    screen = {world = world, player = player, gui = gui, ids = ids}
    note('screen up: video_3d ids ' .. tostring(ids[1]) .. ', ' .. tostring(ids[2]))
end

-- ------------------------------------------------------------------------------------------------------- frame --
local function take_events()
    local n = hf.poll(hf.events, 16, hf.dropped)
    for i = 0, n - 1 do
        local data = hf.events[i].data
        local kind = ffi.cast('uint32_t *', data)[1]
        if kind == ON_STRATAGEM then
            local u = ffi.cast('uint32_t *', data)
            local f = ffi.cast('float *', data)
            local stratagem = tonumber(u[4])
            if TRIGGER[stratagem] then
                pending = {tonumber(f[6]), tonumber(f[7]), tonumber(f[8])}
                note(('%s thrown at (%.1f, %.1f, %.1f)'):format(TRIGGER[stratagem], pending[1], pending[2], pending[3]))
            end
        elseif kind == ON_MISSION_END then
            pending = nil
            drop('mission ended')
        end
    end
end

local function step()
    state.ticks = state.ticks + 1
    if state.gave_up then return end
    if not hf then
        local ok, b = pcall(bind_bridge)
        if not ok then state.gave_up = true; note('BRIDGE_ERROR ' .. tostring(b)); return end
        if not b then
            if state.ticks >= WAIT_TICKS then state.gave_up = true; note('NO_HELLFORGE hellforge_modloader.dll is not loaded') end
            return
        end
        hf = b
        S = rawget(_G, 'stingray')
        if type(S) ~= 'table' then state.gave_up = true; note('NO_STINGRAY the engine Lua API is missing'); return end
        for _, kind in ipairs({ON_STRATAGEM, ON_MISSION_END}) do
            if hf.listen(hf.mod, kind) == 0 then note('listen ' .. kind .. ' refused: ' .. last_reason()) end
        end
        note('ready ' .. state.version .. '; ' .. engine_report())
    end
    take_events()
    if screen and S.Application.main_world() ~= screen.world then drop('world changed') end
    if pending then
        local answer = hf.load_package(hf.mod, hf.package)
        if answer == PACKAGE_RESIDENT then
            local p = pending
            pending = nil
            make_screen(p[1], p[2], p[3])
        elseif answer ~= PACKAGE_LOADING then
            pending = nil
            note('load_package videos_stratagems refused: ' .. last_reason())
        end
    end
end

local previous_update = rawget(_G, 'update')
local function pack(...) return {n = select('#', ...), ...} end
if type(previous_update) == 'function' then
    rawset(_G, 'update', function(...)
        local result = pack(previous_update(...))
        local ok, err = pcall(step)
        if not ok then state.gave_up = true; note('STEP_ERROR ' .. tostring(err)) end
        return unpack(result, 1, result.n)
    end)
    note('WAITING')
else
    note('HALTED no_update_callback')
end
