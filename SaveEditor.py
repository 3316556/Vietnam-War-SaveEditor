#!/usr/bin/env python3
# Vietnam War Save Editor
# Registry: HKCU\SOFTWARE\ThoriumGameLab\Vietnam War
# Float values are stored as IEEE-754 float32 bit patterns in REG_DWORD.

import tkinter as tk
from tkinter import ttk, messagebox
import winreg, struct, re, json, datetime, os, sys

# When frozen by PyInstaller, __file__ lives in a temp extraction dir; resolve
# data/backups next to the .exe instead so they sit in the game folder.
if getattr(sys, 'frozen', False):
    GAME_DIR = os.path.dirname(sys.executable)
else:
    GAME_DIR = os.path.dirname(os.path.abspath(__file__))
REG_PATH    = r"SOFTWARE\ThoriumGameLab\Vietnam War"
HIVE        = winreg.HKEY_CURRENT_USER
BACKUP_DIR  = os.path.join(GAME_DIR, "SaveBackups")
BASES_JSON  = os.path.join(GAME_DIR, "BasesExport.json")
FAV_JSON    = os.path.join(GAME_DIR, "SaveEditorFavorites.json")

# ── type helpers ──────────────────────────────────────────────────────────────

def _strip(n): return re.sub(r'_h\d+$', '', n)

# All floats stored as raw float32 bits in REG_DWORD
def dw2f(v):
    try: return struct.unpack('<f', struct.pack('<I', int(v) & 0xFFFFFFFF))[0]
    except: return 0.0

def f2dw(v):
    try: return struct.unpack('<I', struct.pack('<f', float(v)))[0]
    except: return 0

# Signed int32 <-> DWORD (world coords are stored as signed int in REG_DWORD)
def dw2si(v):
    v = int(v) & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v

def si2dw(v):
    return int(v) & 0xFFFFFFFF

FLOAT_KEYS = {
    'CAim','CArtillery','CFlying','CLeadership','CCamouflage','CEngineering',
    'CCarpentry','CGuerillaWarfare','CGroundAttack','CAntiAircraft','CAirCombat',
    'CDoorGunner','CForwardAirController','CRadioOperator','CSharpshooter',
    'CPerception','CCourage','CMechanic','CMetallurgy','CSocialViet','CReload',
    'CReputation','CPatriotism','CLawAndOrder','CHeartsAndMinds','CHorseControl',
    'CLocomotive','CMountainClimbing','CLuck','CNightPatrol','CAerialRecon',
    'CRadarAvoidance','CCollateralDamage','CCriminalXp','CMentalHealth',
    'CAceOfSpades','CMusket','CRevolver','CSmoking','CIron','CMeat','CCotton',
    'CPlayerPosX','CPlayerPosY','CPlayerPosZ','CPlayerRotY',
    'CMainWeaponCondition','AudioListenerVolume','CIncendiaryWeapons',
    'CNapalm','CArchery','CArchaeology','CJetpack','CSaber','CRidingSpeed',
    'CLastPosPlayerTookAircraftX','CLastPosPlayerTookAircraftY',
    'CLastPosPlayerTookAircraftZ','CHandGrenade',
    # ── added: skills introduced in later game versions (float32, like the rest) ──
    'CSurvival','CSwimming','CTactics','CStamina','CStrength','CTunnelRat',
    'CVigilante','CWarCrimes','CMedic','CSpecialOps','CPoliceXP',
    'CXM148Handling','CXM148Mastery',
}

def is_float(clean): return clean in FLOAT_KEYS

# ── coord helpers ─────────────────────────────────────────────────────────────

def parse_base_coords(clean_name):
    # "CBaseUSA-10124x-28405z", "CBaseVC-10124x-28405z" or "SD_BF_-10124x-28405z"
    for pfx in ('CBaseUSA', 'CBaseVC', 'SD_BF_'):
        if clean_name.startswith(pfx):
            coord = clean_name[len(pfx):]          # "-10124x-28405z"
            xi = coord.index('x')
            x = int(coord[:xi])
            z = int(coord[xi+1:].rstrip('z'))
            return x, z
    return None, None

# ── save data ─────────────────────────────────────────────────────────────────

class SaveData:
    def __init__(self): self.e = {}; self.load()

    def load(self):
        self.e.clear()
        with winreg.OpenKey(HIVE, REG_PATH, 0, winreg.KEY_READ) as k:
            i = 0
            while True:
                try:
                    name, data, rtype = winreg.EnumValue(k, i)
                    self.e[_strip(name)] = {'f': name, 'd': data, 't': rtype}
                    i += 1
                except OSError: break

    def _wr(self, clean, data, rtype=None):
        e = self.e.get(clean)
        if not e: return
        rtype = rtype if rtype is not None else e['t']
        with winreg.OpenKey(HIVE, REG_PATH, 0, winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, e['f'], 0, rtype, data)
        e['d'], e['t'] = data, rtype

    def gi(self, c, df=0):
        e = self.e.get(c)
        return int(e['d']) if e and not isinstance(e['d'], (bytes, bytearray)) else df

    def gf(self, c, df=0.0):
        e = self.e.get(c)
        if not e: return df
        return dw2f(e['d'])

    def gs(self, c, df=''):
        e = self.e.get(c)
        if not e: return df
        if isinstance(e['d'], (bytes, bytearray)):
            return e['d'].split(b'\x00')[0].decode('ascii', 'replace')
        return str(e['d'])

    def si(self, c, v):   self._wr(c, int(v),    winreg.REG_DWORD)
    def sf(self, c, v):   self._wr(c, f2dw(v),   winreg.REG_DWORD)
    def sa(self, c, v, t):self._wr(c, v, t)

    def prefix(self, p):
        return sorted((k, v) for k, v in self.e.items() if k.startswith(p))

    def backup(self):
        out = {}
        for c, e in self.e.items():
            d = list(e['d']) if isinstance(e['d'], (bytes, bytearray)) else e['d']
            out[e['f']] = {'t': e['t'], 'd': d}
        return out

# ── base name lookup ──────────────────────────────────────────────────────────

class BaseNames:
    def __init__(self):
        self._map = {}   # (x,z) → {"name":..., "list":..., "faction":...}
        self.reload()

    def reload(self):
        self._map.clear()
        if not os.path.exists(BASES_JSON):
            return
        try:
            with open(BASES_JSON, encoding='utf-8-sig') as f:
                data = json.load(f)
            for entry in data:
                x, z = int(entry['x']), int(entry['z'])
                self._map[(x, z)] = entry
        except Exception:
            pass

    def get(self, x, z, tolerance=5):
        # Exact match first
        if (x, z) in self._map:
            return self._map[(x, z)]
        # Nearest within tolerance
        best, best_d = None, tolerance + 1
        for (bx, bz), v in self._map.items():
            d = abs(bx - x) + abs(bz - z)
            if d < best_d:
                best_d, best = d, v
        return best

    def loaded(self): return bool(self._map)

# ── favorites ─────────────────────────────────────────────────────────────────

class Favorites:
    def __init__(self):
        self._favs = {}   # coord_key → {"label": str, "note": str}
        self._load()

    def _load(self):
        if os.path.exists(FAV_JSON):
            try:
                with open(FAV_JSON, encoding='utf-8') as f:
                    self._favs = json.load(f)
            except Exception:
                self._favs = {}

    def _save(self):
        with open(FAV_JSON, 'w', encoding='utf-8') as f:
            json.dump(self._favs, f, indent=2, ensure_ascii=False)

    def is_fav(self, key): return key in self._favs
    def all_favs(self): return dict(self._favs)

    def add(self, key, label='', note=''):
        self._favs[key] = {'label': label, 'note': note}
        self._save()

    def remove(self, key):
        self._favs.pop(key, None)
        self._save()

    def update_label(self, key, label):
        if key in self._favs:
            self._favs[key]['label'] = label
            self._save()

    def get_label(self, key):
        return self._favs.get(key, {}).get('label', '')

# ── base map ──────────────────────────────────────────────────────────────────

class BaseMap(tk.Frame):
    _DOT_R   = 5
    _FAC_COL = {0: '#706840', 1: '#2266cc', 2: '#cc3333'}
    _FAV_COL = '#f0c030'

    def __init__(self, parent, select_cb=None, edit_cb=None, save_coords_cb=None):
        super().__init__(parent, bg=BG)
        self._bases   = []   # [(clean, wx, wz, faction, name, is_fav)]
        self._scale   = 0.01
        self._off_x   = 0.0
        self._off_y   = 0.0
        self._fitted  = False
        self._drag    = None
        self._moved   = False
        self._dot_map = {}   # canvas_item_id → clean
        self._sel     = None
        self._select  = select_cb
        self._edit    = edit_cb
        self._save_coords = save_coords_cb

        # Background images (north and south) - locked position
        # MapNorth
        self._img_n_pil  = None
        self._img_n_tk   = None
        self._img_n_id   = None
        self._img_n_wx0  = -27520.0
        self._img_n_wz_top = 23340.0
        self._img_n_wspan = 35200.0
        self._img_n_sx   = 100.0
        self._img_n_sy   = 100.0
        # MapSouth
        self._img_s_pil  = None
        self._img_s_tk   = None
        self._img_s_id   = None
        self._img_s_wx0  = -18860.0
        self._img_s_wz_top = -6660.0
        self._img_s_wspan = 35200.0
        self._img_s_sx   = 100.0
        self._img_s_sy   = 100.0
        self._load_bg_images()

        c = tk.Canvas(self, bg='#0e1008', highlightthickness=0)
        c.pack(fill='both', expand=True)
        self._c = c

        c.bind('<Configure>',               self._on_resize)
        c.bind('<MouseWheel>',             self._on_wheel)
        c.bind('<ButtonPress-1>',          self._on_pan_press)
        c.bind('<B1-Motion>',              self._on_pan_drag)
        c.bind('<ButtonRelease-1>',        self._on_pan_release)
        c.bind('<Shift-ButtonPress-1>',    self._on_shift_press)
        c.bind('<Shift-B1-Motion>',        self._on_shift_drag)
        c.bind('<Shift-ButtonRelease-1>',  self._on_shift_release)
        c.bind('<Control-ButtonRelease-1>',self._on_ctrl_release)
        c.bind('<Motion>',                 self._on_motion)

        # Zoom/fit buttons (top-left overlay)
        ov = tk.Frame(self, bg='#181810')
        ov.place(relx=0.0, rely=0.0, anchor='nw', x=6, y=6)
        for txt, cmd in [('+', lambda: self._zoom_at(1.3)),
                         ('−', lambda: self._zoom_at(1/1.3)),
                         ('⊙', self.fit)]:
            tk.Button(ov, text=txt, command=cmd, bg='#181810', fg=FGA,
                      font=('Consolas',11,'bold'), width=2, relief='flat',
                      cursor='hand2').pack(pady=1, padx=1)

        # Legend (bottom-right)
        leg = tk.Frame(self, bg='#0e1008')
        leg.place(relx=1.0, rely=1.0, anchor='se', x=-6, y=-6)
        for col, lbl in [('#2266cc','USA'), ('#cc3333','VC/NVA'), ('#706840','Neutral'),
                         ('#f0c030','★ Favorite')]:
            row = tk.Frame(leg, bg='#0e1008')
            row.pack(anchor='e', pady=0)
            tk.Label(row, text='●', bg='#0e1008', fg=col,
                     font=('Consolas',9)).pack(side='left')
            tk.Label(row, text=lbl, bg='#0e1008', fg='#808060',
                     font=('Consolas',8)).pack(side='left', padx=2)

        # Tooltip
        self._tip = tk.Label(self, bg='#2a2818', fg=FGA, font=('Consolas',8),
                              padx=5, pady=2, relief='flat', borderwidth=1,
                              highlightthickness=1, highlightbackground='#505030')

        # World-coord readout (top-right)
        self._coord_lbl = tk.Label(self, bg='#0e1008', fg='#504838',
                                    font=('Consolas',7), padx=3)
        self._coord_lbl.place(relx=1.0, rely=0.0, anchor='ne', x=-4, y=4)


    # ── coordinate transform ────────────────────────────────────────────────────
    def _to_canvas(self, wx, wz):
        return (wx * self._scale + self._off_x,
                -wz * self._scale + self._off_y)   # flip Z → north=up

    def _to_world(self, px, py):
        return ((px - self._off_x) / self._scale,
                -(py - self._off_y) / self._scale)

    # ── public API ──────────────────────────────────────────────────────────────
    def set_bases(self, bases):
        self._bases = bases
        self._fitted = False
        self._draw()

    def fit(self):
        if not self._bases: return
        xs = [b[1] for b in self._bases]
        zs = [b[2] for b in self._bases]
        w = self._c.winfo_width(); h = self._c.winfo_height()
        if w < 10 or h < 10: self.after(80, self.fit); return
        pad = 48
        span_x = max(max(xs) - min(xs), 1)
        span_z = max(max(zs) - min(zs), 1)
        self._scale = min((w - 2*pad) / span_x, (h - 2*pad) / span_z)
        cx = (min(xs) + max(xs)) / 2
        cz = (min(zs) + max(zs)) / 2
        self._off_x = w / 2 - cx *  self._scale
        self._off_y = h / 2 + cz *  self._scale  # flipped
        self._fitted = True
        self._draw()

    def select(self, clean):
        self._sel = clean
        self._draw()

    # ── drawing ─────────────────────────────────────────────────────────────────
    def _draw(self):
        c = self._c; c.delete('all'); self._dot_map.clear()
        self._img_n_id = None; self._img_s_id = None
        w = c.winfo_width(); h = c.winfo_height()
        self._draw_backgrounds()
        if not self._bases:
            c.create_text(max(w//2, 10), max(h//2, 10),
                          text='No base data\nLoad game once to generate BasesExport.json',
                          fill='#404030', font=('Consolas',9), justify='center')
            return
        if not self._fitted:
            self.after(80, self.fit); return

        r = self._DOT_R
        for clean, wx, wz, faction, name, is_fav in self._bases:
            px, py = self._to_canvas(wx, wz)
            if px < -20 or py < -20 or px > w+20 or py > h+20: continue
            col     = self._FAC_COL.get(faction, '#706840')
            is_sel  = (clean == self._sel)
            outline = 'white' if is_sel else (self._FAV_COL if is_fav else '')
            ow = 2 if (is_sel or is_fav) else 0
            dr = r+2 if (is_sel or is_fav) else r
            oid = c.create_oval(px-dr, py-dr, px+dr, py+dr,
                                fill=col, outline=outline, width=ow)
            self._dot_map[oid] = clean

    # ── background images ───────────────────────────────────────────────────────
    def _load_bg_images(self):
        from PIL import Image
        for name, var_pil in [('mapnorth.png', '_img_n_pil'), ('mapsouth.png', '_img_s_pil')]:
            path = os.path.join(GAME_DIR, name)
            if not os.path.exists(path): continue
            try:
                img = Image.open(path).convert('RGBA')
                max_w = 2048
                if img.width > max_w:
                    h = int(img.height * max_w / img.width)
                    _r = getattr(getattr(Image, 'Resampling', None), 'LANCZOS', Image.LANCZOS)
                    img = img.resize((max_w, h), _r)
                setattr(self, var_pil, img)
            except Exception:
                pass

    def _draw_backgrounds(self):
        c = self._c
        from PIL import Image, ImageTk
        _r = getattr(getattr(Image, 'Resampling', None), 'BILINEAR', Image.BILINEAR)

        def _draw_img(pil, id_var, wx0, wz_top, wspan, sx, sy, tk_var):
            if pil is None: return
            iw, ih = pil.size
            world_w = wspan * (sx / 100.0)
            world_h = wspan * (ih / iw) * (sy / 100.0)
            px0, py0 = self._to_canvas(wx0, wz_top)
            px1, py1 = self._to_canvas(wx0 + world_w, wz_top - world_h)
            cw = max(int(px1 - px0), 1)
            ch = max(int(py1 - py0), 1)
            try:
                setattr(self, tk_var, ImageTk.PhotoImage(pil.resize((cw, ch), _r)))
                img_id = c.create_image(int(px0), int(py0), anchor='nw', image=getattr(self, tk_var))
                c.tag_lower(img_id)
                setattr(self, id_var, img_id)
            except Exception:
                pass

        # Draw north first (bottom layer), then south (top layer)
        _draw_img(self._img_n_pil, '_img_n_id', self._img_n_wx0, self._img_n_wz_top,
                  self._img_n_wspan, self._img_n_sx, self._img_n_sy, '_img_n_tk')
        _draw_img(self._img_s_pil, '_img_s_id', self._img_s_wx0, self._img_s_wz_top,
                  self._img_s_wspan, self._img_s_sx, self._img_s_sy, '_img_s_tk')

    # ── interactions ────────────────────────────────────────────────────────────
    def _zoom_at(self, factor, cx=None, cy=None):
        if cx is None:
            cx = (self._c.winfo_width()  or 400) / 2
            cy = (self._c.winfo_height() or 400) / 2
        wx, wz = self._to_world(cx, cy)
        self._scale *= factor
        self._off_x = cx - wx * self._scale
        self._off_y = cy + wz * self._scale
        self._fitted = True
        self._draw()

    def _on_wheel(self, event):
        self._zoom_at(1.15 if event.delta > 0 else 1/1.15, event.x, event.y)

    def _on_pan_press(self, event):
        self._drag = {'type': 'pan', 'start': (event.x, event.y)}
        self._moved = False

    def _on_pan_drag(self, event):
        if not self._drag or self._drag.get('type') != 'pan': return
        dx = event.x - self._drag['start'][0]; dy = event.y - self._drag['start'][1]
        if abs(dx)+abs(dy) > 2: self._moved = True
        self._off_x += dx; self._off_y += dy
        self._drag['start'] = (event.x, event.y)
        self._fitted = True
        self._draw()

    def _on_pan_release(self, event):
        if not self._drag or self._drag.get('type') != 'pan': return
        if not self._moved:
            best_d, best_clean = float('inf'), None
            for oid, clean in self._dot_map.items():
                bb = self._c.bbox(oid)
                if not bb: continue
                mcx = (bb[0]+bb[2])/2; mcy = (bb[1]+bb[3])/2
                d = (mcx-event.x)**2 + (mcy-event.y)**2
                if d < best_d: best_d, best_clean = d, clean
            if best_clean and best_d < (self._DOT_R*5)**2:
                self._sel = best_clean
                self._draw()
                if self._select: self._select(best_clean)
        self._drag = None; self._moved = False

    def _on_shift_press(self, event):
        best_d, best_clean = float('inf'), None
        for oid, clean in self._dot_map.items():
            bb = self._c.bbox(oid)
            if not bb: continue
            mcx = (bb[0]+bb[2])/2; mcy = (bb[1]+bb[3])/2
            d = (mcx-event.x)**2 + (mcy-event.y)**2
            if d < best_d: best_d, best_clean = d, clean

        if best_clean and best_d < (self._DOT_R*5)**2:
            self._drag = {'type': 'node', 'clean': best_clean, 'start': (event.x, event.y)}
        self._moved = False

    def _on_shift_drag(self, event):
        if not self._drag or self._drag.get('type') != 'node': return
        dx = event.x - self._drag['start'][0]; dy = event.y - self._drag['start'][1]
        if abs(dx)+abs(dy) > 2: self._moved = True

        if self._moved:
            clean = self._drag['clean']
            wx, wz = self._to_world(event.x, event.y)
            for i, b in enumerate(self._bases):
                if b[0] == clean:
                    self._bases[i] = (clean, wx, wz, b[3], b[4], b[5])
                    break
        self._draw()

    def _on_shift_release(self, event):
        if not self._drag or self._drag.get('type') != 'node': return

        if self._moved:
            clean = self._drag['clean']
            wx, wz = self._to_world(event.x, event.y)
            b = next((b for b in self._bases if b[0] == clean), None)
            if b and self._save_coords:
                faction = b[3]
                self.after(2000, lambda: self._save_coords(clean, int(wx), int(wz), faction))

        self._drag = None; self._moved = False

    def _on_ctrl_release(self, event):
        if not self._edit: return
        best_d, best_clean = float('inf'), None
        for oid, clean in self._dot_map.items():
            bb = self._c.bbox(oid)
            if not bb: continue
            mcx = (bb[0]+bb[2])/2; mcy = (bb[1]+bb[3])/2
            d = (mcx-event.x)**2 + (mcy-event.y)**2
            if d < best_d: best_d, best_clean = d, clean
        if best_clean and best_d < (self._DOT_R*5)**2:
            self._edit(best_clean)

    def _on_resize(self, event):
        if not self._fitted: self.fit()
        else: self._draw()

    def _on_motion(self, event):
        wx, wz = self._to_world(event.x, event.y)
        self._coord_lbl.config(text=f'X={int(wx)}  Z={int(wz)}')
        best_d, best_clean = float('inf'), None
        for oid, clean in self._dot_map.items():
            bb = self._c.bbox(oid)
            if not bb: continue
            mcx = (bb[0]+bb[2])/2; mcy = (bb[1]+bb[3])/2
            d = (mcx-event.x)**2 + (mcy-event.y)**2
            if d < best_d: best_d, best_clean = d, clean
        if best_clean and best_d < (self._DOT_R*6)**2:
            b = next((b for b in self._bases if b[0] == best_clean), None)
            if b:
                _, wx2, wz2, _, name, is_fav = b
                hint = '  [Ctrl+click to edit]' if self._edit else ''
                self._tip.config(text=f'{"★ " if is_fav else ""}{name}  [{wx2}, {wz2}]{hint}')
                tx = min(event.x+14, max(self._c.winfo_width()-160, 4))
                ty = max(event.y-28, 4)
                self._tip.place(x=tx, y=ty)
                return
        self._tip.place_forget()


# ── theme ─────────────────────────────────────────────────────────────────────

BG  = '#1a1a1a'
BG2 = '#242420'
BG3 = '#2e2e28'
FG  = '#c8b560'
FGA = '#e8d080'
GRN = '#60a060'
STAR_ON  = '#f0c030'
STAR_OFF = '#444430'

# ── helpers ───────────────────────────────────────────────────────────────────

def _scrollable(parent):
    outer = ttk.Frame(parent)
    canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
    sb = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
    canvas.configure(yscrollcommand=sb.set)
    sb.pack(side='right', fill='y')
    canvas.pack(side='left', fill='both', expand=True)
    inner = ttk.Frame(canvas)
    wid = canvas.create_window((0, 0), window=inner, anchor='nw')
    def _resize(e): canvas.configure(scrollregion=canvas.bbox('all'))
    def _width(e): canvas.itemconfig(wid, width=e.width)
    inner.bind('<Configure>', _resize)
    canvas.bind('<Configure>', _width)
    canvas.bind_all('<MouseWheel>', lambda e: canvas.yview_scroll(int(-e.delta/120), 'units'))
    return outer, inner

def _section(parent, title):
    lf = ttk.LabelFrame(parent, text=f'  {title}  ', padding=6)
    lf.pack(fill='x', padx=10, pady=6)
    return lf

def _row(parent, row, label, var, kind='int', col=0, width=14):
    tk.Label(parent, text=label+':', bg=BG, fg=FG, font=('Consolas',9),
             anchor='e', width=28).grid(row=row, column=col*2, sticky='e', padx=(8,4), pady=2)
    if kind == 'bool':
        w = ttk.Checkbutton(parent, variable=var)
        w.grid(row=row, column=col*2+1, sticky='w', padx=4, pady=2)
        return w
    w = ttk.Entry(parent, textvariable=var, width=width, font=('Consolas',10))
    w.grid(row=row, column=col*2+1, sticky='w', padx=4, pady=2)
    return w

def _btn(parent, text, cmd, color=BG3, side='left', padx=4, pady=2):
    b = tk.Button(parent, text=text, command=cmd, bg=color, fg=FGA,
                  font=('Consolas',9,'bold'), relief='flat', padx=8, pady=3, cursor='hand2')
    b.pack(side=side, padx=padx, pady=pady)
    return b

# ── app ────────────────────────────────────────────────────────────────────────

RANKS = [
    'E-1 Private','E-2 Private','E-3 PFC','E-4 Specialist','E-4 Corporal',
    'E-5 Sergeant','E-6 Staff Sergeant','E-7 SFC','E-8 Master Sergeant',
    'E-9 Sergeant Major','W-1 Warrant Officer','W-2 CWO','O-1 2nd Lieutenant',
    'O-2 1st Lieutenant','O-3 Captain','O-4 Major','O-5 Lt Colonel',
    'O-6 Colonel','O-7 Brigadier General','O-8 Major General',
]
BRANCH_US = {0:'Infantry',1:'Armor',2:'Artillery',3:'Air Cavalry',
             4:'Special Forces',5:'Marines',6:'Pilot',7:'Navy SEALs'}

# Indexed world-object groups: (label, key prefix, [(field suffix, column label, kind)])
# kind: 'str' = ASCII (read-only), 'int' = DWORD int, 'sint' = signed int32 (coords)
_UNIT_COMMON = [('BaseID','Base ID','str'),('ConvoyType','Type','int'),('HP','HP','int'),
                ('posX','Pos X','sint'),('posZ','Pos Z','sint')]
UNIT_GROUPS = [
    ('US Convoys',      'CConvoy',         _UNIT_COMMON),
    ('VC Convoys',      'CConvoyVC',       _UNIT_COMMON),
    ('Heli Groups',     'CHeliGroup',      _UNIT_COMMON),
    ('US Squads',       'CSquad',          [('BaseID','Base ID','str'),('HP','HP','int'),
                                            ('posX','Pos X','sint'),('posZ','Pos Z','sint'),
                                            ('ARVN','ARVN','int'),('SF','SF','int'),
                                            ('CombatEngineerSquad','Engineer','int')]),
    ('VC Squads',       'CSquadVC',        [('BaseID','Base ID','str'),('HP','HP','int'),
                                            ('posX','Pos X','sint'),('posZ','Pos Z','sint'),
                                            ('NVA','NVA','int'),('SF','SF','int')]),
    ('Abandoned Bases', 'CAbandonedBases', [('','Value','int')]),
]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Vietnam War — Save Editor')
        self.geometry('1080x740')
        self.configure(bg=BG)
        self._style()
        self.sd   = SaveData()
        self.bn   = BaseNames()
        self.favs = Favorites()
        self._vars = {}
        self._build()
        self._populate()

    # ── style ──────────────────────────────────────────────────────────────────

    def _style(self):
        s = ttk.Style(); s.theme_use('clam')
        s.configure('.',             background=BG,  foreground=FG,  font=('Consolas',10))
        s.configure('TNotebook',     background=BG,  borderwidth=0)
        s.configure('TNotebook.Tab', background=BG2, foreground=FG,  padding=[12,5])
        s.map('TNotebook.Tab',       background=[('selected',BG3)], foreground=[('selected',FGA)])
        s.configure('TFrame',        background=BG)
        s.configure('TLabel',        background=BG,  foreground=FG,  font=('Consolas',9))
        s.configure('TLabelframe',   background=BG,  foreground=FGA)
        s.configure('TLabelframe.Label', background=BG, foreground=FGA, font=('Consolas',9,'bold'))
        s.configure('TEntry',        fieldbackground=BG2, foreground=FGA, insertcolor='white')
        s.configure('TCheckbutton',  background=BG,  foreground=FG)
        s.configure('TCombobox',     fieldbackground=BG2, foreground=FGA)
        s.configure('TScrollbar',    background=BG2, troughcolor=BG, arrowcolor=FG)
        s.configure('Treeview',      background=BG2, foreground=FG,
                     fieldbackground=BG2, font=('Consolas',9), rowheight=22)
        s.configure('Treeview.Heading', background=BG3, foreground=FGA, font=('Consolas',9,'bold'))
        s.map('Treeview',            background=[('selected','#3a3a20')])

    # ── build ──────────────────────────────────────────────────────────────────

    def _build(self):
        hdr = tk.Frame(self, bg='#0d0d0a')
        hdr.pack(fill='x')
        tk.Label(hdr, text='  ★  VIETNAM WAR — SAVE EDITOR  ★',
                 bg='#0d0d0a', fg='#d4a020', font=('Consolas',13,'bold')).pack(side='left', pady=6)
        bf = tk.Frame(hdr, bg='#0d0d0a')
        bf.pack(side='right', padx=8)
        _btn(bf, 'Backup',    self._do_backup)
        _btn(bf, 'Reload',    self._do_reload)
        _btn(bf, 'Save All',  self._do_save, '#4a4a10')

        self._status = tk.StringVar()
        tk.Label(self, textvariable=self._status, bg='#0d0d0a', fg=GRN,
                 font=('Consolas',8), anchor='w', padx=10).pack(side='bottom', fill='x')

        nb = ttk.Notebook(self)
        nb.pack(fill='both', expand=True, padx=6, pady=4)
        self._tabs = {}
        for t in ['Character','Resources','Skills','Weapons','Campaign','Bases','Units','StayDead','Raw']:
            f = ttk.Frame(nb); nb.add(f, text=t); self._tabs[t] = f

        self._build_character()
        self._build_resources()
        self._build_skills()
        self._build_weapons()
        self._build_campaign()
        self._build_bases()
        self._build_units()
        self._build_staydead()
        self._build_raw()

    # ── var factory ────────────────────────────────────────────────────────────

    def _iv(self, k, d=0):
        v = tk.IntVar(value=d); self._vars[k] = ('int', v); return v

    def _fv(self, k, d=0.0):
        v = tk.StringVar(value=f'{d:.4f}'); self._vars[k] = ('float', v); return v

    def _bv(self, k, d=0):
        v = tk.BooleanVar(value=bool(d)); self._vars[k] = ('bool', v); return v

    def _set(self, k, val):
        e = self._vars.get(k)
        if not e: return
        t, v = e
        try:
            if t == 'float': v.set(f'{float(val):.4f}')
            elif t == 'bool': v.set(bool(int(val)))
            else: v.set(int(val))
        except: pass

    # ── CHARACTER ──────────────────────────────────────────────────────────────

    def _build_character(self):
        outer, inner = _scrollable(self._tabs['Character'])
        outer.pack(fill='both', expand=True)
        qf = tk.Frame(inner, bg=BG); qf.pack(fill='x', padx=10, pady=4)
        _btn(qf, 'Full Health',  lambda: self._set('CHealth', 100))
        _btn(qf, 'Max Mental',   lambda: self._set('CMentalHealth', 100.0))
        _btn(qf, 'Clear Deaths', lambda: self._set('CDeaths', 0))
        _btn(qf, 'Max Rank',     lambda: self._set('CPlayerRank', len(RANKS)-1))

        sec = _section(inner, 'Stats')
        for r, (k, lbl) in enumerate([
            ('CHealth','Health (0-100)'), ('CDeaths','Deaths'), ('CKills','Kills'),
            ('CFriendlyKills','Friendly Kills'), ('CiviliansKilled','Civilians Killed'),
            ('AnimalsKilled','Animals Killed'), ('BattlefieldRevives','BF Revives'),
            ('CDaysSpentInHospital','Days in Hospital'),
        ]):
            _row(sec, r, lbl, self._iv(k))
        _row(sec, r+1, 'Mental Health', self._fv('CMentalHealth'), 'float')

        sec2 = _section(inner, 'Identity & Flags')
        r = 0
        tk.Label(sec2, text='Rank:', bg=BG, fg=FG, font=('Consolas',9),
                 anchor='e', width=28).grid(row=r, column=0, sticky='e', padx=(8,4))
        self._rank_var = tk.IntVar()
        self._vars['CPlayerRank'] = ('int', self._rank_var)
        self._rank_cb = ttk.Combobox(sec2, values=RANKS, state='readonly', width=30, font=('Consolas',9))
        self._rank_cb.grid(row=r, column=1, sticky='w', padx=4, pady=2)
        self._rank_cb.bind('<<ComboboxSelected>>', lambda e: self._rank_var.set(RANKS.index(self._rank_cb.get())))
        r += 1

        tk.Label(sec2, text='US Branch:', bg=BG, fg=FG, font=('Consolas',9),
                 anchor='e', width=28).grid(row=r, column=0, sticky='e', padx=(8,4))
        self._branch_var = tk.IntVar()
        self._vars['CArmyBranchTypeUS'] = ('int', self._branch_var)
        self._branch_cb = ttk.Combobox(sec2, values=[f'{k}: {v}' for k,v in BRANCH_US.items()],
                                       state='readonly', width=30, font=('Consolas',9))
        self._branch_cb.grid(row=r, column=1, sticky='w', padx=4, pady=2)
        self._branch_cb.bind('<<ComboboxSelected>>', lambda e: self._branch_var.set(
            int(self._branch_cb.get().split(':')[0])))
        r += 1

        for k, lbl, kind in [
            ('CSoldiersInPlayerSquad','Squad Size','int'),
            ('CDogType','Dog Type','int'),
            ('CCareerMode','Career Mode','bool'),
            ('CInHawaii','In Hawaii','bool'),
            ('CInUSA','In USA','bool'),
        ]:
            _row(sec2, r, lbl, self._bv(k) if kind=='bool' else self._iv(k), kind)
            r += 1

        sec3 = _section(inner, 'Position')
        for r, (k, lbl) in enumerate([
            ('CPlayerPosX','Pos X'), ('CPlayerPosY','Pos Y'), ('CPlayerPosZ','Pos Z'),
            ('CPlayerRotY','Rot Y'),
        ]):
            _row(sec3, r, lbl, self._fv(k), 'float')
        _row(sec3, r+1, 'Is Flying', self._bv('CPlayerIsFlying'), 'bool')

    # ── RESOURCES ──────────────────────────────────────────────────────────────

    def _build_resources(self):
        outer, inner = _scrollable(self._tabs['Resources'])
        outer.pack(fill='both', expand=True)
        qf = tk.Frame(inner, bg=BG); qf.pack(fill='x', padx=10, pady=4)
        _btn(qf, 'Max Cash',  lambda: self._set('CDollars', 9999999))
        _btn(qf, 'Max Bank',  lambda: self._set('CDollarsInBankACcount', 9999999))
        _btn(qf, 'Max Materials', self._max_res)

        sec = _section(inner, 'Currency')
        _row(sec, 0, 'Dollars (Cash)', self._iv('CDollars'))
        _row(sec, 1, 'Dollars (Bank)', self._iv('CDollarsInBankACcount'))

        sec2 = _section(inner, 'Raw Materials')
        for r, (k, lbl) in enumerate([('CIron','Iron'),('CMeat','Meat'),('CCotton','Cotton')]):
            _row(sec2, r, lbl, self._fv(k), 'float')

        # ── added in later game versions (integer stockpiles) ──
        sec3 = _section(inner, 'Base Stockpiles')
        stockpiles = [
            ('CWood','Wood'),('CStone','Stone'),('CFoodStored','Food'),
            ('CFuelStored','Fuel'),('CWaterStored','Water'),
            ('CMunitionsStored','Munitions'),('CBuildSuppliesStored','Build Supplies'),
            ('CReinforcementPoints','Reinforcement Points'),
        ]
        for i, (k, lbl) in enumerate(stockpiles):
            _row(sec3, i//2, lbl, self._iv(k), 'int', col=i%2)
        self._stockpile_keys = [k for k, _ in stockpiles]

    def _max_res(self):
        for k in ('CIron','CMeat','CCotton'):
            self._set(k, 9999.0)
        for k in getattr(self, '_stockpile_keys', []):
            self._set(k, 9999)

    # ── SKILLS ─────────────────────────────────────────────────────────────────

    def _build_skills(self):
        outer, inner = _scrollable(self._tabs['Skills'])
        outer.pack(fill='both', expand=True)
        qf = tk.Frame(inner, bg=BG); qf.pack(fill='x', padx=10, pady=4)
        _btn(qf, 'Max All Skills (300)', self._max_skills)
        _btn(qf, 'Zero All Skills',      self._zero_skills)

        SKILLS = [
            ('CAim','Aim'),('CArtillery','Artillery'),('CFlying','Flying'),
            ('CLeadership','Leadership'),('CCamouflage','Camouflage'),
            ('CEngineering','Engineering'),('CCarpentry','Carpentry'),
            ('CGuerillaWarfare','Guerrilla Warfare'),('CGroundAttack','Ground Attack'),
            ('CAntiAircraft','Anti-Aircraft'),('CAirCombat','Air Combat'),
            ('CDoorGunner','Door Gunner'),('CForwardAirController','FAC'),
            ('CRadioOperator','Radio Operator'),('CSharpshooter','Sharpshooter'),
            ('CPerception','Perception'),('CCourage','Courage'),('CMechanic','Mechanic'),
            ('CMetallurgy','Metallurgy'),('CSocialViet','Social (Vietnamese)'),
            ('CReload','Reload Speed'),('CReputation','Reputation'),
            ('CPatriotism','Patriotism'),('CLawAndOrder','Law & Order'),
            ('CHeartsAndMinds','Hearts & Minds'),('CHorseControl','Horse Control'),
            ('CLocomotive','Locomotive'),('CMountainClimbing','Mountain Climbing'),
            ('CLuck','Luck'),('CNightPatrol','Night Patrol'),('CAerialRecon','Aerial Recon'),
            ('CRadarAvoidance','Radar Avoidance'),('CCollateralDamage','Collateral Damage'),
            ('CCriminalXp','Criminal XP'),('CAceOfSpades','Ace of Spades'),
            ('CMusket','Musket'),('CRevolver','Revolver'),('CSmoking','Smoking'),
            ('CIncendiaryWeapons','Incendiary Weapons'),('CNapalm','Napalm'),
            ('CArchery','Archery'),('CArchaeology','Archaeology'),
            # ── added in later game versions ──
            ('CSurvival','Survival'),('CSwimming','Swimming'),('CTactics','Tactics'),
            ('CStamina','Stamina'),('CStrength','Strength'),('CTunnelRat','Tunnel Rat'),
            ('CVigilante','Vigilante'),('CWarCrimes','War Crimes'),('CMedic','Medic'),
            ('CSpecialOps','Special Ops'),('CPoliceXP','Police XP'),
            ('CXM148Handling','XM148 Handling'),('CXM148Mastery','XM148 Mastery'),
        ]
        sec = _section(inner, 'Skill Values  (float)')
        for i, (k, lbl) in enumerate(SKILLS):
            _row(sec, i//2, lbl, self._fv(k), 'float', col=i%2)

    def _max_skills(self):
        _skip = {'CPlayerPosX','CPlayerPosY','CPlayerPosZ','CPlayerRotY',
                 'AudioListenerVolume','CMainWeaponCondition','CIron','CMeat',
                 'CCotton','CMentalHealth'}
        for k,(t,v) in self._vars.items():
            if k in FLOAT_KEYS and k not in _skip:
                v.set('300.0000')
        self._status.set('All skills → 300 (click Save All)')

    def _zero_skills(self):
        _skip = {'CPlayerPosX','CPlayerPosY','CPlayerPosZ','CPlayerRotY',
                 'AudioListenerVolume','CMainWeaponCondition','CIron','CMeat',
                 'CCotton','CMentalHealth'}
        for k,(t,v) in self._vars.items():
            if k in FLOAT_KEYS and k not in _skip:
                v.set('0.0000')

    # ── WEAPONS ────────────────────────────────────────────────────────────────

    def _build_weapons(self):
        outer, inner = _scrollable(self._tabs['Weapons'])
        outer.pack(fill='both', expand=True)
        sec = _section(inner, 'Equipped Weapons  (integer IDs)')
        for r, (k, lbl) in enumerate([
            ('CMainWeapon','Main Weapon ID'), ('CSecondaryWeapon','Secondary Weapon ID'),
            ('CSidearm','Sidearm ID'), ('CMeleeWeapon','Melee Weapon ID'),
        ]):
            _row(sec, r, lbl, self._iv(k))
        _row(sec, r+1, 'Main Weapon Condition', self._fv('CMainWeaponCondition'), 'float')

        sec2 = _section(inner, 'Equipment Slots  (integer IDs)')
        for r, (k, lbl) in enumerate([
            ('CEquipmentHead','Head Slot ID'), ('CEquipmentBody','Body Slot ID'),
            ('CEquipmentLegs','Legs Slot ID'),
        ]):
            _row(sec2, r, lbl, self._iv(k))

        sec3 = _section(inner, 'Items')
        _row(sec3, 0, 'Grenades', self._iv('CHandGrenade'))
        _row(sec3, 1, 'Radio PRR9', self._bv('CRadioPRR9'), 'bool')

    # ── CAMPAIGN ───────────────────────────────────────────────────────────────

    def _build_campaign(self):
        outer, inner = _scrollable(self._tabs['Campaign'])
        outer.pack(fill='both', expand=True)
        qf = tk.Frame(inner, bg=BG); qf.pack(fill='x', padx=10, pady=4)
        _btn(qf, 'Complete All Missions', self._complete_missions)

        sec = _section(inner, 'Game Time')
        for r,(k,lbl) in enumerate([('CGameMonths','Months'),('CGameDays','Days'),
                                     ('CGameHours','Hours'),('CGameMinutes','Minutes')]):
            _row(sec, r, lbl, self._iv(k))

        sec2 = _section(inner, 'War Status')
        for r,(k,lbl) in enumerate([
            ('ActiveSector','Active Sector'),('BasesFoundAsUS','Bases Found (US)'),
            ('CMissionsCompletedCount','Missions Completed'),('COrdersCompleted','Orders Completed'),
            ('CProvincesCleared','Provinces Cleared'),('CInfantrySquadsCount','US Infantry Squads'),
            ('CInfantrySquadsCountVC','VC Infantry Squads'),('CAirCavalryCount','Air Cavalry Groups'),
            # ── added in later game versions ──
            ('CStrongholdsConquered','Strongholds Conquered'),
            ('CTotalVictoryPointsTaken','Total Victory Points'),
            ('CSupplyGlobalUS','Global Supply (US)'),('CSupplyGlobalVC','Global Supply (VC)'),
            ('CBuiltObjectsCount','Built Objects'),('CBaseBuiltByPlayerCount','Bases Built'),
            ('CStartYear','Start Year'),('CXp','XP'),('CXpTotal','XP Total'),
        ]):
            _row(sec2, r, lbl, self._iv(k))
        _row(sec2, r+1, 'Hearts & Minds', self._fv('CHeartsAndMinds'), 'float')

        sec3 = _section(inner, 'Region Points')
        for r,(k,lbl) in enumerate([
            ('CSaigonPointsTaken','Saigon'),('CDMZPointsTaken','DMZ'),
            ('CHighlandsPointsTaken','Highlands'),('CMekongPointsTaken','Mekong'),
            ('CLaosPointsTaken','Laos'),('CCambodiaPointsTaken','Cambodia'),
        ]):
            _row(sec3, r, lbl, self._iv(k))

        sec4 = _section(inner, 'Province Cleared Flags')
        for i in range(20):
            _row(sec4, i//2, f'Province {i}', self._bv(f'CProvinceCleared{i}'), 'bool', col=i%2)

    def _complete_missions(self):
        for i in range(8):
            k = f'CMissionsCompleted{i}'
            if k in self._vars: self._vars[k][1].set(9)
        if 'CMissionsCompletedCount' in self._vars:
            self._vars['CMissionsCompletedCount'][1].set(8)

    # ── BASES ──────────────────────────────────────────────────────────────────

    def _build_bases(self):
        f = self._tabs['Bases']

        # ── toolbar ────────────────────────────────────────────────────────────
        top = tk.Frame(f, bg=BG)
        top.pack(fill='x', padx=8, pady=4)

        tk.Label(top, text='Filter:', bg=BG, fg=FG, font=('Consolas',9)).pack(side='left')
        self._base_filter = tk.StringVar()
        self._base_filter.trace_add('write', lambda *_: self._refresh_bases())
        ttk.Entry(top, textvariable=self._base_filter, width=20).pack(side='left', padx=4)

        tk.Label(top, text='Faction:', bg=BG, fg=FG, font=('Consolas',9)).pack(side='left', padx=(10,2))
        self._base_faction_filt = tk.StringVar(value='All')
        fc = ttk.Combobox(top, textvariable=self._base_faction_filt, width=14,
                          values=['All','★ Favorites','Neutral (0)','USA (1)','VC/NVA (2)'],
                          state='readonly')
        fc.pack(side='left')
        fc.bind('<<ComboboxSelected>>', lambda e: self._refresh_bases())

        # Names status
        names_ok = self.bn.loaded()
        nstatus = '✓ Names loaded' if names_ok else '⚠ No BasesExport.json — load game to generate'
        tk.Label(top, text=nstatus, bg=BG, fg=GRN if names_ok else '#c08020',
                 font=('Consolas',8)).pack(side='left', padx=12)

        btn_row = tk.Frame(f, bg=BG)
        btn_row.pack(fill='x', padx=8, pady=2)
        _btn(btn_row, 'Capture All → USA',   self._capture_all_usa)
        _btn(btn_row, 'Release All → VC',    self._capture_all_vc)
        _btn(btn_row, 'Reload Names',         self._reload_names)

        # ── split pane: list (left) + map (right) ──────────────────────────────
        paned = tk.PanedWindow(f, orient='horizontal', bg='#282818',
                               sashwidth=5, sashrelief='flat', sashpad=2)
        paned.pack(fill='both', expand=True, padx=4, pady=2)

        # Left: treeview
        left = tk.Frame(paned, bg=BG)
        paned.add(left, minsize=280, width=500)

        cols = ('fav','name','coords','list','faction')
        tree = ttk.Treeview(left, columns=cols, show='headings', selectmode='browse')
        tree.heading('fav',     text='★')
        tree.heading('name',    text='Base Name')
        tree.heading('coords',  text='Coordinates (X, Z)')
        tree.heading('list',    text='List')
        tree.heading('faction', text='Faction')
        tree.column('fav',     width=28, anchor='center', stretch=False)
        tree.column('name',    width=280, stretch=True)
        tree.column('coords',  width=170, anchor='center', stretch=False)
        tree.column('list',    width=80,  anchor='center', stretch=False)
        tree.column('faction', width=100, anchor='center', stretch=False)
        vsb = ttk.Scrollbar(left, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side='right', fill='y')
        tree.pack(fill='both', expand=True)
        tree.tag_configure('usa',  foreground='#4080c0')
        tree.tag_configure('vc',   foreground='#c04040')
        tree.tag_configure('neu',  foreground='#808060')
        tree.tag_configure('fav',  foreground=STAR_ON)
        tree.bind('<Double-1>',         self._on_base_dbl)
        tree.bind('<Button-3>',         self._on_base_rclick)
        tree.bind('<<TreeviewSelect>>', self._on_base_tree_select)
        self._base_tree = tree

        # Right: map canvas
        right = tk.Frame(paned, bg=BG)
        paned.add(right, minsize=200)
        self._base_map = BaseMap(right, select_cb=self._on_map_select,
                                 edit_cb=self._edit_base_label_from_map,
                                 save_coords_cb=self._save_base_coords)
        self._base_map.pack(fill='both', expand=True)

    def _faction_lbl(self, v):
        return {0:'Neutral (0)',1:'USA (1)',2:'VC/NVA (2)'}.get(v, str(v))

    def _base_display_name(self, clean, x, z):
        # 1. Favorite custom label
        fav_lbl = self.favs.get_label(clean)
        if fav_lbl:
            return fav_lbl
        # 2. From BasesExport.json
        entry = self.bn.get(x, z)
        if entry:
            return entry.get('name', '')
        # 3. Fallback: raw coord string (strip whichever base prefix is present)
        for pfx in ('CBaseUSA', 'CBaseVC'):
            if clean.startswith(pfx):
                return clean[len(pfx):]
        return clean

    def _refresh_bases(self):
        tree = self._base_tree
        tree.delete(*tree.get_children())
        filt  = self._base_filter.get().lower()
        ff    = self._base_faction_filt.get()
        rows  = []
        map_bases = []

        # Build merged set: JSON is authoritative for faction/name;
        # registry entries override faction only if explicitly player-modified.
        # Key: canonical clean name → (x, z, faction, lst)
        merged = {}  # clean → (x, z, faction, lst)

        # 1. Seed from JSON (all known bases)
        for (x, z), bn_entry in self.bn._map.items():
            clean = f'CBaseUSA{x}x{z}z'
            faction = bn_entry.get('faction', 0)
            lst     = bn_entry.get('list', '?')
            merged[clean] = (x, z, faction, lst)

        # 2. Registry entries: add any not in JSON, keep JSON faction for the rest.
        #    Includes both CBaseUSA* and CBaseVC* keys (VC keys added in later versions).
        for pfx in ('CBaseUSA', 'CBaseVC'):
            for clean, e in self.sd.prefix(pfx):
                x, z = parse_base_coords(clean)
                if x is None: continue
                if clean not in merged:
                    bn_entry = self.bn.get(x, z)
                    # Registry value is the live owner faction; prefer it for VC keys.
                    faction  = int(e['d'])
                    lst      = bn_entry.get('list', '?') if bn_entry else '?'
                    merged[clean] = (x, z, faction, lst)

        for clean, (x, z, val, lst) in merged.items():
            name      = self._base_display_name(clean, x, z)
            coord_str = f'{x:>7}, {z:>7}'
            is_fav    = self.favs.is_fav(clean)
            map_bases.append((clean, x, z, val, name, is_fav))
            if filt and filt not in name.lower() and filt not in coord_str.lower(): continue
            if ff == '★ Favorites' and not is_fav: continue
            if ff == 'Neutral (0)' and val != 0: continue
            if ff == 'USA (1)'     and val != 1: continue
            if ff == 'VC/NVA (2)' and val != 2: continue
            rows.append((clean, name, coord_str, lst, val, is_fav))

        for clean, name, coord_str, lst, val, is_fav in rows:
            tags = [{0:'neu',1:'usa',2:'vc'}.get(val,'neu')]
            if is_fav: tags.append('fav')
            star = '★' if is_fav else '☆'
            tree.insert('', 'end', iid=clean,
                        values=(star, name, coord_str, lst, self._faction_lbl(val)),
                        tags=tuple(tags))

        self._base_map.set_bases(map_bases)

    def _on_base_dbl(self, event):
        region = self._base_tree.identify('column', event.x, event.y)
        sel = self._base_tree.selection()
        if not sel: return
        clean = sel[0]
        # Click on star column → toggle favorite
        if region == '#1':
            self._toggle_fav(clean)
            return
        self._open_base_editor(clean)

    def _on_base_rclick(self, event):
        item = self._base_tree.identify_row(event.y)
        if not item: return
        self._base_tree.selection_set(item)
        menu = tk.Menu(self, tearoff=0, bg=BG2, fg=FGA, font=('Consolas',9))
        menu.add_command(label='Set → USA (1)',    command=lambda: self._set_base_faction(item, 1))
        menu.add_command(label='Set → VC/NVA (2)', command=lambda: self._set_base_faction(item, 2))
        menu.add_command(label='Set → Neutral (0)',command=lambda: self._set_base_faction(item, 0))
        menu.add_separator()
        if self.favs.is_fav(item):
            menu.add_command(label='★ Remove from Favorites', command=lambda: self._toggle_fav(item))
            menu.add_command(label='✏ Edit Favorite Label…',   command=lambda: self._edit_fav_label(item))
        else:
            menu.add_command(label='☆ Add to Favorites',       command=lambda: self._toggle_fav(item))
        menu.post(event.x_root, event.y_root)

    def _toggle_fav(self, clean):
        if self.favs.is_fav(clean):
            self.favs.remove(clean)
            self._status.set(f'Removed {clean} from favorites')
        else:
            x, z = parse_base_coords(clean)
            name = self._base_display_name(clean, x, z) if x is not None else ''
            self.favs.add(clean, label=name)
            self._status.set(f'Added {clean} to favorites')
        self._refresh_bases()

    def _edit_fav_label(self, clean):
        cur = self.favs.get_label(clean)
        d = tk.Toplevel(self)
        d.title('Edit Favorite Label')
        d.configure(bg=BG)
        d.resizable(False, False)
        tk.Label(d, text='Custom label:', bg=BG, fg=FGA, font=('Consolas',9,'bold')).pack(padx=16, pady=(12,4))
        v = tk.StringVar(value=cur)
        ttk.Entry(d, textvariable=v, width=36, font=('Consolas',10)).pack(padx=16, pady=4)
        def _apply():
            self.favs.update_label(clean, v.get())
            self._refresh_bases(); d.destroy()
        ttk.Button(d, text='Save', command=_apply).pack(pady=8)

    def _open_base_editor(self, clean):
        e = self.sd.e.get(clean)
        if not e: return
        x, z   = parse_base_coords(clean)
        name   = self._base_display_name(clean, x, z) if x is not None else clean
        cur    = int(e['d'])
        is_fav = self.favs.is_fav(clean)

        d = tk.Toplevel(self)
        d.title('Base Editor')
        d.configure(bg=BG)
        d.resizable(False, False)

        tk.Label(d, text=name, bg=BG, fg=FGA, font=('Consolas',10,'bold')).pack(padx=20, pady=(14,2))
        tk.Label(d, text=f'Key: {clean}', bg=BG, fg='#707060', font=('Consolas',8)).pack()
        if x is not None:
            tk.Label(d, text=f'Coords: X={x}  Z={z}', bg=BG, fg='#707060', font=('Consolas',8)).pack()

        # Faction
        tk.Label(d, text='Faction:', bg=BG, fg=FG, font=('Consolas',9)).pack(pady=(10,2))
        fv = tk.IntVar(value=cur)
        rb_frame = tk.Frame(d, bg=BG)
        rb_frame.pack()
        for val, lbl, col in [(0,'Neutral','#808060'),(1,'USA','#4080c0'),(2,'VC/NVA','#c04040')]:
            ttk.Radiobutton(rb_frame, text=f'{lbl} ({val})', variable=fv, value=val).pack(side='left', padx=12)

        # Favorite toggle
        sep = ttk.Separator(d, orient='horizontal')
        sep.pack(fill='x', padx=16, pady=8)
        fav_btn_text = tk.StringVar(value='★ Remove from Favorites' if is_fav else '☆ Add to Favorites')
        def _toggle():
            self._toggle_fav(clean)
            fav_btn_text.set('★ Remove from Favorites' if self.favs.is_fav(clean) else '☆ Add to Favorites')
        tk.Button(d, textvariable=fav_btn_text, command=_toggle, bg=BG3, fg=STAR_ON,
                  font=('Consolas',9,'bold'), relief='flat', padx=10, pady=3).pack(pady=2)

        def _apply():
            self.sd.si(clean, fv.get())
            self._refresh_bases()
            d.destroy()
            self._status.set(f'{name} → faction {fv.get()} (written)')
        ttk.Button(d, text='Apply Faction', command=_apply).pack(pady=10)

    def _set_base_faction(self, clean, val):
        self.sd.si(clean, val)
        self._refresh_bases()
        self._status.set(f'{clean} → faction {val}')

    def _capture_all_usa(self):
        if not messagebox.askyesno('Capture All', 'Set ALL bases to USA (1)?'): return
        for pfx in ('CBaseUSA', 'CBaseVC'):
            for clean, e in self.sd.prefix(pfx):
                self.sd.si(clean, 1)
        self._refresh_bases()

    def _capture_all_vc(self):
        if not messagebox.askyesno('Release All', 'Set ALL bases to VC/NVA (2)?'): return
        for pfx in ('CBaseUSA', 'CBaseVC'):
            for clean, e in self.sd.prefix(pfx):
                self.sd.si(clean, 2)
        self._refresh_bases()

    def _reload_names(self):
        self.bn.reload()
        self._refresh_bases()
        status = f'Reloaded names — {len(self.bn._map)} bases' if self.bn.loaded() else 'No BasesExport.json found'
        self._status.set(status)

    def _on_base_tree_select(self, event):
        sel = self._base_tree.selection()
        if sel: self._base_map.select(sel[0])

    def _on_map_select(self, clean):
        tree = self._base_tree
        if tree.exists(clean):
            tree.selection_set(clean)
            tree.see(clean)
        else:
            x, z = parse_base_coords(clean)
            name = self._base_display_name(clean, x, z) if x is not None else clean
            self._status.set(f'Map: {name}  [{x}, {z}]  (hidden by filter)')

    def _edit_base_label_from_map(self, clean):
        x, z = parse_base_coords(clean)
        name = self._base_display_name(clean, x, z) if x is not None else clean
        cur  = self.favs.get_label(clean)

        d = tk.Toplevel(self)
        d.title('Edit Base Label')
        d.configure(bg=BG)
        d.resizable(False, False)
        d.transient(self)
        tk.Label(d, text=name, bg=BG, fg=FGA, font=('Consolas',10,'bold')).pack(padx=16, pady=(12,2))
        if x is not None:
            tk.Label(d, text=f'X={x}  Z={z}', bg=BG, fg='#707060', font=('Consolas',8)).pack()
        tk.Label(d, text='Custom label:', bg=BG, fg=FG, font=('Consolas',9)).pack(pady=(10,2))
        v = tk.StringVar(value=cur)
        ent = ttk.Entry(d, textvariable=v, width=36, font=('Consolas',10))
        ent.pack(padx=16, pady=4)
        ent.focus_set(); ent.select_range(0, 'end')

        def _apply():
            lbl = v.get().strip()
            if lbl:
                if not self.favs.is_fav(clean):
                    self.favs.add(clean, label=lbl)
                else:
                    self.favs.update_label(clean, lbl)
            self._refresh_bases()
            self._status.set(f'Label: {lbl!r} → {clean}')
            d.destroy()

        d.bind('<Return>', lambda _e: _apply())
        d.bind('<Escape>', lambda _e: d.destroy())
        bf = tk.Frame(d, bg=BG); bf.pack(pady=10)
        ttk.Button(bf, text='Save',   command=_apply).pack(side='left', padx=6)
        ttk.Button(bf, text='Cancel', command=d.destroy).pack(side='left', padx=6)

    def _save_base_coords(self, clean, x, z, faction):
        new_clean = f'CBaseUSA{x}x{z}z'
        e = self.sd.e.get(clean)
        if not e: return
        self.sd._wr(clean, faction, winreg.REG_DWORD)
        if clean != new_clean:
            self.sd._wr(new_clean, faction, winreg.REG_DWORD)
            e_new = self.sd.e.get(new_clean)
            if e_new:
                e_new['d'] = faction
        self._status.set(f'Base moved to [{x}, {z}]')
        self._refresh_bases()

    # ── UNITS (indexed world objects) ────────────────────────────────────────────

    def _build_units(self):
        f = self._tabs['Units']
        top = tk.Frame(f, bg=BG); top.pack(fill='x', padx=8, pady=4)
        tk.Label(top, text='Group:', bg=BG, fg=FG, font=('Consolas',9)).pack(side='left')
        self._unit_group = tk.StringVar(value=UNIT_GROUPS[0][0])
        cb = ttk.Combobox(top, textvariable=self._unit_group, state='readonly', width=18,
                          values=[g[0] for g in UNIT_GROUPS])
        cb.pack(side='left', padx=4)
        cb.bind('<<ComboboxSelected>>', lambda e: self._refresh_units())
        tk.Label(top, text='double-click a row to edit  ·  coords are signed',
                 bg=BG, fg='#505040', font=('Consolas',8)).pack(side='left', padx=10)
        self._unit_count_lbl = tk.Label(top, text='', bg=BG, fg=GRN, font=('Consolas',8))
        self._unit_count_lbl.pack(side='right')

        tree = ttk.Treeview(f, show='headings', selectmode='browse')
        vsb = ttk.Scrollbar(f, orient='vertical',   command=tree.yview)
        hsb = ttk.Scrollbar(f, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side='right', fill='y'); hsb.pack(side='bottom', fill='x')
        tree.pack(fill='both', expand=True, padx=6, pady=2)
        tree.bind('<Double-1>', self._on_unit_dbl)
        self._unit_tree = tree

    def _unit_spec(self):
        name = self._unit_group.get()
        return next((g for g in UNIT_GROUPS if g[0] == name), UNIT_GROUPS[0])

    def _unit_indices(self, prefix, fields):
        suffixes = '|'.join(re.escape(fs) for fs, _, _ in fields)
        rx = re.compile('^' + re.escape(prefix) + r'(\d+)(?:' + suffixes + r')$')
        idxs = set()
        for k in self.sd.e:
            m = rx.match(k)
            if m: idxs.add(int(m.group(1)))
        return sorted(idxs)

    def _unit_val(self, prefix, idx, suffix, kind):
        e = self.sd.e.get(f'{prefix}{idx}{suffix}')
        if not e: return ''
        d = e['d']
        if isinstance(d, (bytes, bytearray)):
            return d.split(b'\x00')[0].decode('ascii', 'replace')
        if kind == 'sint': return str(dw2si(d))
        return str(int(d))

    def _refresh_units(self):
        tree = self._unit_tree
        label, prefix, fields = self._unit_spec()
        cols = ['idx'] + [fs or 'value' for fs, _, _ in fields]
        tree.configure(columns=cols)
        tree.delete(*tree.get_children())
        tree.heading('idx', text='#'); tree.column('idx', width=44, anchor='center', stretch=False)
        for fs, lbl, kind in fields:
            cid = fs or 'value'
            tree.heading(cid, text=lbl)
            w = 220 if kind == 'str' else 90
            tree.column(cid, width=w, anchor='w' if kind == 'str' else 'center',
                        stretch=(kind == 'str'))
        idxs = self._unit_indices(prefix, fields)
        for idx in idxs:
            vals = [idx] + [self._unit_val(prefix, idx, fs, kind) for fs, _, kind in fields]
            tree.insert('', 'end', iid=str(idx), values=tuple(vals))
        self._unit_count_lbl.config(text=f'{len(idxs)} entries')

    def _on_unit_dbl(self, event):
        sel = self._unit_tree.selection()
        if not sel: return
        idx = int(sel[0])
        label, prefix, fields = self._unit_spec()
        editable = [(fs, lbl, kind) for fs, lbl, kind in fields if kind in ('int', 'sint')]
        if not editable: return

        d = tk.Toplevel(self); d.title(f'{label} #{idx}'); d.configure(bg=BG); d.resizable(False, False)
        d.transient(self)
        tk.Label(d, text=f'{label} #{idx}', bg=BG, fg=FGA, font=('Consolas',10,'bold')).pack(padx=16, pady=(12,2))
        # Read-only string fields (e.g. BaseID) shown for context
        for fs, lbl, kind in fields:
            if kind == 'str':
                sval = self._unit_val(prefix, idx, fs, kind)
                tk.Label(d, text=f'{lbl}: {sval or "(empty)"}', bg=BG, fg='#707060',
                         font=('Consolas',8)).pack()
        grid = tk.Frame(d, bg=BG); grid.pack(padx=16, pady=8)
        vars_ = {}
        for r, (fs, lbl, kind) in enumerate(editable):
            tk.Label(grid, text=f'{lbl}:', bg=BG, fg=FG, font=('Consolas',9),
                     anchor='e', width=12).grid(row=r, column=0, sticky='e', padx=(0,6), pady=2)
            v = tk.StringVar(value=self._unit_val(prefix, idx, fs, kind))
            ttk.Entry(grid, textvariable=v, width=16, font=('Consolas',10)).grid(row=r, column=1, pady=2)
            vars_[fs] = (v, kind)

        def _apply():
            try:
                for fs, (v, kind) in vars_.items():
                    val = int(v.get())
                    self.sd._wr(f'{prefix}{idx}{fs}', si2dw(val) if kind == 'sint' else val,
                                winreg.REG_DWORD)
            except ValueError as ex:
                messagebox.showerror('Invalid', str(ex), parent=d); return
            self._refresh_units(); d.destroy()
            self._status.set(f'{label} #{idx} updated')
        bf = tk.Frame(d, bg=BG); bf.pack(pady=8)
        ttk.Button(bf, text='Apply',  command=_apply).pack(side='left', padx=6)
        ttk.Button(bf, text='Cancel', command=d.destroy).pack(side='left', padx=6)
        d.bind('<Return>', lambda _e: _apply())
        d.bind('<Escape>', lambda _e: d.destroy())

    # ── STAYDEAD ───────────────────────────────────────────────────────────────

    def _build_staydead(self):
        outer, inner = _scrollable(self._tabs['StayDead'])
        outer.pack(fill='both', expand=True)
        sec = _section(inner, 'StayDead Mod State')
        for r, (k, lbl) in enumerate([
            ('SD_HasData','Has Saved Data'),('SD_ZSU_Count','ZSU57 Count'),
            ('SD_ZIS_Count','ZIS151 Count'),('SD_SA2_Count','SA2 Count'),
            ('SD_Hawk_Count','Hawk Radar Count'),('SD_GTU_Count','USA Towers'),
            ('SD_GTV_Count','VC Towers'),
        ]):
            if k == 'SD_HasData':
                _row(sec, r, lbl, self._bv(k), 'bool')
            else:
                _row(sec, r, lbl, self._iv(k))

        sec2 = _section(inner, 'Base Faction Overrides (SD_BF_*)')
        cols = ('fav','name','key','faction')
        tree = ttk.Treeview(sec2, columns=cols, show='headings', height=10)
        tree.heading('fav',    text='★')
        tree.heading('name',   text='Base Name')
        tree.heading('key',    text='SD_BF Key (coords)')
        tree.heading('faction',text='Faction')
        tree.column('fav',    width=28,  anchor='center', stretch=False)
        tree.column('name',   width=240, stretch=True)
        tree.column('key',    width=200, stretch=False)
        tree.column('faction',width=100, anchor='center', stretch=False)
        vsb2 = ttk.Scrollbar(sec2, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=vsb2.set)
        vsb2.pack(side='right', fill='y')
        tree.pack(fill='both', expand=True)
        tree.tag_configure('usa', foreground='#4080c0')
        tree.tag_configure('vc',  foreground='#c04040')
        tree.bind('<Double-1>', self._on_sdbf_dbl)
        self._sd_bf_tree = tree

        bf = tk.Frame(sec2, bg=BG); bf.pack(fill='x', pady=2)
        _btn(bf, 'Clear All SD_BF_ Keys', self._clear_sd_bf)

    def _refresh_sd_bf(self):
        tree = self._sd_bf_tree
        tree.delete(*tree.get_children())
        for clean, e in self.sd.prefix('SD_BF_'):
            v    = int(e['d'])
            x, z = parse_base_coords(clean)
            bn   = self.bn.get(x, z) if x is not None else None
            name = bn.get('name','') if bn else ''
            if not name and x is not None:
                name = f'{x}, {z}'
            tag  = {1:'usa',2:'vc'}.get(v,'')
            star = '★' if self.favs.is_fav(clean) else '☆'
            tree.insert('', 'end', iid=clean,
                        values=(star, name, clean, self._faction_lbl(v)), tags=(tag,))

    def _on_sdbf_dbl(self, event):
        sel = self._sd_bf_tree.selection()
        if not sel: return
        clean = sel[0]
        e = self.sd.e.get(clean)
        if not e: return
        d = tk.Toplevel(self); d.title('SD_BF Faction'); d.configure(bg=BG); d.resizable(False,False)
        tk.Label(d, text=clean, bg=BG, fg=FGA, font=('Consolas',9,'bold')).pack(padx=16,pady=(12,4))
        v = tk.IntVar(value=int(e['d']))
        for val, lbl in [(0,'Neutral'),(1,'USA'),(2,'VC/NVA')]:
            ttk.Radiobutton(d, text=f'{lbl} ({val})', variable=v, value=val).pack(anchor='w', padx=24)
        def _apply():
            self.sd.si(clean, v.get()); self._refresh_sd_bf(); d.destroy()
        ttk.Button(d, text='Apply', command=_apply).pack(pady=10)

    def _clear_sd_bf(self):
        if not messagebox.askyesno('Clear SD_BF', 'Delete all SD_BF_* keys?'): return
        to_del = [k for k in self.sd.e if k.startswith('SD_BF_')]
        with winreg.OpenKey(HIVE, REG_PATH, 0, winreg.KEY_WRITE) as k:
            for clean in to_del:
                e = self.sd.e[clean]
                try: winreg.DeleteValue(k, e['f'])
                except: pass
        for clean in to_del: del self.sd.e[clean]
        self._refresh_sd_bf()
        self._status.set(f'Deleted {len(to_del)} SD_BF_ keys')

    # ── RAW ────────────────────────────────────────────────────────────────────

    def _build_raw(self):
        f = self._tabs['Raw']
        top = tk.Frame(f, bg=BG); top.pack(fill='x', padx=8, pady=4)
        tk.Label(top, text='Search:', bg=BG, fg=FG, font=('Consolas',9)).pack(side='left')
        self._raw_search = tk.StringVar()
        self._raw_search.trace_add('write', lambda *_: self._refresh_raw())
        ttk.Entry(top, textvariable=self._raw_search, width=32).pack(side='left', padx=4)
        tk.Label(top, text='dbl-click to edit', bg=BG, fg='#505040', font=('Consolas',8)).pack(side='left', padx=8)

        cols = ('name','type','value')
        tree = ttk.Treeview(f, columns=cols, show='headings')
        tree.heading('name',  text='Key Name');  tree.column('name',  width=340, stretch=True)
        tree.heading('type',  text='Type');      tree.column('type',  width=70,  anchor='center', stretch=False)
        tree.heading('value', text='Value');     tree.column('value', width=220, stretch=True)
        vsb = ttk.Scrollbar(f, orient='vertical',   command=tree.yview)
        hsb = ttk.Scrollbar(f, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side='right', fill='y'); hsb.pack(side='bottom', fill='x')
        tree.pack(fill='both', expand=True, padx=6, pady=2)
        tree.bind('<Double-1>', self._on_raw_dbl)
        self._raw_tree = tree

    def _raw_display(self, clean, e):
        d = e['d']
        if isinstance(d, (bytes, bytearray)):
            return 'str', d.split(b'\x00')[0].decode('ascii','replace')
        if is_float(clean):
            f = dw2f(d)
            return 'float', f'{f:.6g}'
        return 'int', str(d)

    def _refresh_raw(self):
        tree = self._raw_tree; tree.delete(*tree.get_children())
        srch = self._raw_search.get().lower()
        for clean, e in sorted(self.sd.e.items()):
            if srch and srch not in clean.lower(): continue
            t, v = self._raw_display(clean, e)
            tree.insert('', 'end', iid=clean, values=(clean, t, v))

    def _on_raw_dbl(self, event):
        sel = self._raw_tree.selection()
        if not sel: return
        clean = sel[0]; e = self.sd.e.get(clean)
        if not e: return
        t, cur = self._raw_display(clean, e)
        if t == 'str': return
        d = tk.Toplevel(self); d.title(f'Edit: {clean}'); d.configure(bg=BG); d.resizable(False,False)
        tk.Label(d, text=clean, bg=BG, fg=FGA, font=('Consolas',9,'bold')).pack(padx=16,pady=(12,2))
        tk.Label(d, text=f'Type: {t}', bg=BG, fg='#707060', font=('Consolas',8)).pack()
        v = tk.StringVar(value=cur)
        ttk.Entry(d, textvariable=v, width=30, font=('Consolas',10)).pack(padx=16, pady=8)
        def _apply():
            try:
                if t == 'float': self.sd.sf(clean, float(v.get()))
                else: self.sd.si(clean, int(v.get()))
                self._refresh_raw(); d.destroy()
                self._status.set(f'{clean} → {v.get()}')
            except ValueError as ex: messagebox.showerror('Invalid', str(ex), parent=d)
        ttk.Button(d, text='Apply', command=_apply).pack(pady=6)

    # ── populate ───────────────────────────────────────────────────────────────

    def _populate(self):
        sd = self.sd
        for clean, (t, var) in self._vars.items():
            if clean not in sd.e: continue
            d = sd.e[clean]['d']
            if isinstance(d, (bytes, bytearray)): continue
            try:
                if t == 'float': var.set(f'{dw2f(d):.4f}')
                elif t == 'bool': var.set(bool(sd.gi(clean)))
                else: var.set(sd.gi(clean))
            except: pass

        rank = sd.gi('CPlayerRank', 0)
        self._rank_var.set(rank)
        if 0 <= rank < len(RANKS): self._rank_cb.set(RANKS[rank])

        br = sd.gi('CArmyBranchTypeUS', 0)
        self._branch_var.set(br)
        self._branch_cb.set(f'{br}: {BRANCH_US.get(br,"?")}')

        self._refresh_bases()
        self._refresh_units()
        self._refresh_sd_bf()
        self._refresh_raw()
        self._status.set(f'Loaded — {len(sd.e)} registry keys  |  {len(self.bn._map)} base names  |  {len(self.favs.all_favs())} favorites')

    # ── actions ────────────────────────────────────────────────────────────────

    def _do_save(self):
        written = 0; errs = []
        for clean, (t, var) in self._vars.items():
            if clean not in self.sd.e: continue
            try:
                if t == 'float': self.sd.sf(clean, float(var.get()))
                elif t == 'bool': self.sd.si(clean, 1 if var.get() else 0)
                else: self.sd.si(clean, int(var.get()))
                written += 1
            except Exception as ex: errs.append(f'{clean}: {ex}')
        try:
            self.sd.si('CPlayerRank', self._rank_var.get())
            self.sd.si('CArmyBranchTypeUS', self._branch_var.get())
        except: pass
        if errs: messagebox.showwarning('Partial Save', '\n'.join(errs[:10]))
        self._status.set(f'Saved {written} fields' + (f' ({len(errs)} errors)' if errs else ''))

    def _do_reload(self):
        self.sd.load(); self.bn.reload()
        self._populate()
        self._status.set(f'Reloaded — {len(self.sd.e)} keys')

    def _do_backup(self):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        path = os.path.join(BACKUP_DIR, f'save_backup_{ts}.json')
        with open(path, 'w') as fp: json.dump(self.sd.backup(), fp, indent=2)
        self._status.set(f'Backup → {path}')
        messagebox.showinfo('Backup', f'Saved to:\n{path}')


# ── entry point ───────────────────────────────────────────────────────────────

if __name__ == '__main__':
    try:
        winreg.OpenKey(HIVE, REG_PATH, 0, winreg.KEY_READ).Close()
    except OSError:
        root = tk.Tk(); root.withdraw()
        from tkinter import messagebox as mb
        mb.showerror('Not Found',
                     'Registry key not found:\n' + REG_PATH +
                     '\n\nLoad a save in-game first, then run this editor.')
        raise SystemExit(1)
    App().mainloop()
