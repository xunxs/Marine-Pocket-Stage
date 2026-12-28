# -*- coding: utf-8 -*-
"""
gfx_preview.py — software mock of REAPER's ReaScript `gfx_*` API (PIL backend)
Drives the *real* MARINE_VSTAGE_Panel.lua through lupa and renders frames to PNG.

"""
import os, sys, math, time, json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))

import lupa
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = 'C:/Windows/Fonts/'
FONT_FILES = {
    'microsoft yahei ui': {'': 'msyh.ttc', 'b': 'msyhbd.ttc'},
    'segoe ui': {'': 'segoeui.ttf', 'b': 'segoeuib.ttf', 'i': 'segoeuii.ttf', 'bi': 'segoeuiz.ttf', 'sb': 'seguisb.ttf', 'sbi': 'seguisbi.ttf', 'l': 'segoeuil.ttf'},
    'consolas': {'': 'consola.ttf', 'b': 'consolab.ttf', 'i': 'consolai.ttf', 'bi': 'consolaz.ttf'},
    'georgia': {'': 'georgia.ttf', 'b': 'georgiab.ttf', 'i': 'georgiai.ttf', 'bi': 'georgiaz.ttf'},
    'trebuchet ms': {'': 'trebuc.ttf', 'b': 'trebucbd.ttf', 'i': 'trebucit.ttf', 'bi': 'trebucbi.ttf'},
    'verdana': {'': 'verdana.ttf', 'b': 'verdanab.ttf', 'i': 'verdanai.ttf', 'bi': 'verdanaz.ttf'},
    'impact': {'': 'impact.ttf', 'b': 'impact.ttf', 'i': 'impact.ttf', 'bi': 'impact.ttf'},
    'comic sans ms': {'': 'comic.ttf', 'b': 'comicbd.ttf', 'i': 'comici.ttf', 'bi': 'comicz.ttf'},
}

MOCK_LUA = r"""
H = {
  ps = 0, pos = 0, bpm = 123, pkL = 0, pkR = 0, time = 0,
  mx = -100, my = -100, cap = 0, tname = "(no track)", projlen = 155,
  ch = 0, acc_amp = 0.0, clicks = {}, quit = false,
  sel_start = 0, sel_end = 155, loop = 0,
}
gfx = { mouse_x = -100, mouse_y = -100, mouse_cap = 0, mouse_wheel = 0, mouse_hwheel = 0, w = 660, h = 462 }
function gfx.dock(v, ...) return py_dock(v) end
function gfx.init(a,b,c,d,e,f) py_init(a,b,c,d,e,f); gfx.w = py_win_w(); gfx.h = py_win_h() end
local current_dest=-1
function gfx.setimgdim(i,w,h) py_setimgdim(i,w,h) end
function gfx.set(r,g,b,a,mode)
  local dest=gfx.dest or -1
  if current_dest~=dest then current_dest=dest; py_dest(dest) end
  py_set(r,g,b,a)
end
function gfx.rect(x,y,w,h,filled) py_rect(x,y,w,h,filled) end
function gfx.circle(x,y,r,fill,aa) py_circle(x,y,r,fill,aa) end
function gfx.line(x1,y1,x2,y2,aa) py_line(x1,y1,x2,y2) end
function gfx.triangle(...) py_triangle({...}) end
function gfx.setfont(idx,face,sz,flags) py_setfont(idx,face,sz,flags) end
function gfx.measurestr(s) return py_measure(s) end
function gfx.measurechar(c) return py_measurechar(c) end
function gfx.drawstr(s,flags,right,bottom) py_drawstr(s,flags,right,bottom) end
function gfx.loadimg(slot,path) return py_loadimg(slot,path) end
function gfx.blit(a,b,c,d,e,f,g,h,i,j,k) py_blit(a,b,c,d,e,f,g,h,i,j,k) end
function gfx.getchar(k)
  if k==65537 then return H.flags or 7 end
  return H.ch or 0
end
function gfx.update() end
function gfx.quit() H.quit = true end

reaper = {}
function reaper.time_precise() return H.time end
function reaper.defer(fn) _defer = fn end
function reaper.GetPlayState() return H.ps end
function reaper.GetPlayPosition() return H.pos end
function reaper.Master_GetTempo() return H.bpm end
function reaper.GetMasterTrack() return {master=true} end
TR_OBJ = {tr=1}
function reaper.GetSelectedTrack() return H.no_track and nil or TR_OBJ end
function reaper.GetTrack() return TR_OBJ end
function reaper.Track_GetPeakInfo(tr, ch) if ch == 0 then return H.pkL else return H.pkR end end
function reaper.GetSetMediaTrackInfo_String(tr, k, s, b) return true, H.tname end
function reaper.Main_OnCommand(c, f) H.clicks[#H.clicks+1] = c end
function reaper.GetExtState() return "" end
function reaper.GetProjectLength() return H.projlen end
function reaper.CountTracks() return 1 end
function reaper.CreateTrackAudioAccessor(tr) return "ACC" end
function reaper.DestroyAudioAccessor(a) end
function reaper.GetAudioAccessorStartTime(a) return 0 end
function reaper.GetAudioAccessorEndTime(a) return H.projlen end
function reaper.new_array(n) return {} end
function reaper.GetAudioAccessorSamples(acc, sr, nch, start, n, buf)
  local amp = H.acc_amp
  for i = 1, n do
    local t = start + (i - 1) / sr
    local v = 0
    if amp > 0 then
      v = amp * (0.34 * math.sin(2*math.pi*123.0*t) + 0.26 * math.sin(2*math.pi*731.0*t + 1.1)
        + 0.20 * math.sin(2*math.pi*1493.0*t + 0.4) + 0.14 * math.sin(2*math.pi*2287.0*t + 2.0)
        + 0.07 * math.sin(2*math.pi*3103.0*t + 0.9))
      local env = 0.55 + 0.45 * math.sin(2*math.pi*4.0*t)
      v = v * env
    end
    buf[i] = v
  end
  return amp > 0 and 1 or 0
end
function reaper.GetPlayStateEx() return H.ps end
function reaper.GetSetRepeat() return 0, 0 end
function reaper.GetMediaSourceSampleRate() return 44100 end
function reaper.ShowConsoleMsg(s) H.err = (H.err or "") .. s end
"""


class PanelPreview:
    def __init__(self, lua_path, scale=2, dock_size=None, auto_dock=True):
        self.S = scale
        self.dock_size = dock_size
        self.dockstate = 0
        self.auto_dock = auto_dock
        self.force_dock = bool(dock_size)
        self.lua_path = os.path.abspath(lua_path)
        self.win_w = self.win_h = None
        self.img = None
        self.draw = None
        self.col = (1.0, 1.0, 1.0, 1.0)
        self.font = None
        self.font_key = None
        self.font_px = 16
        self.images = {}
        self.buffers = {}
        self.blit_cache = {}
        self.rt = lupa.LuaRuntime(unpack_returned_tuples=True)
        g = self.rt.globals()
        for name in ('py_init', 'py_set', 'py_rect', 'py_circle', 'py_line', 'py_triangle',
                     'py_setfont', 'py_measure', 'py_measurechar', 'py_drawstr',
                     'py_loadimg', 'py_blit', 'py_dock', 'py_win_w', 'py_win_h',
                     'py_setimgdim', 'py_dest'):
            fn = getattr(self, name)

            def _wrap(*a, _fn=fn, _n=name):
                try:
                    return _fn(*a)
                except Exception as exc:
                    print('PYCB ERROR', _n, [type(x).__name__ for x in a], a)
                    raise
            setattr(g, name, _wrap)
        self.rt.execute(MOCK_LUA)
        self.H = g.H
        with open(self.lua_path, encoding='utf-8') as script:
            src = script.read()
        loader = self.rt.eval('function(src, name) return load(src, name) end')
        lf = loader(src, '@' + self.lua_path.replace('\\', '/'))
        if isinstance(lf, tuple):
            raise RuntimeError('load failed: ' + str(lf[1]))
        if lf is None:
            raise RuntimeError('load failed: ' + self.lua_path)
        self.exec_func = lf
        self.exec_func()

    # ------------------------------------------------------------------ gfx hooks
    def py_init(self, *args):
        title = args[0] if len(args) > 0 else ''
        w = args[1] if len(args) > 1 else 600
        h = args[2] if len(args) > 2 else 360
        if self.force_dock:
            w, h = self.dock_size
            self.dockstate = 1
        self.resize(int(w), int(h))

    def resize(self, w, h):
        self.win_w, self.win_h = int(w), int(h)
        self.img = Image.new('RGB', (self.win_w * self.S, self.win_h * self.S), (0, 0, 0))
        self.py_dest(-1)
        self.blit_cache = {}
        g = self.rt.globals()
        g.gfx.w = self.win_w
        g.gfx.h = self.win_h

    def py_win_w(self):
        return self.win_w

    def py_win_h(self):
        return self.win_h

    def py_dock(self, v=None):
        if v is None or v == -1 or (not self.auto_dock and not self.force_dock):
            return self.dockstate
        self.dockstate = int(v)
        if (self.dockstate & 1) == 1 and self.dock_size:
            self.resize(*self.dock_size)
        return self.dockstate

    def py_setimgdim(self, slot, w, h):
        self.buffers[int(slot)] = Image.new('RGB', (int(w*self.S),int(h*self.S)))

    def py_dest(self, slot):
        self.target = self.img if slot == -1 else self.buffers[int(slot)]
        self.draw = ImageDraw.Draw(self.target, 'RGBA')

    def py_set(self, *args):
        r = float(args[0] or 0); g = float(args[1] or 0); b = float(args[2] or 0)
        a = float(args[3]) if len(args) > 3 and args[3] is not None else 1.0
        self.col = (max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)), max(0.0, min(1.0, a)))

    def _rgba(self):
        r, g, b, a = self.col
        return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)), int(round(a * 255)))

    def py_rect(self, x, y, w, h, filled=None):
        S = self.S
        x0, y0 = round(x * S), round(y * S)
        w0, h0 = round(w * S), round(h * S)
        if w0 <= 0 or h0 <= 0:
            return
        self.draw.rectangle([x0, y0, x0 + w0 - 1, y0 + h0 - 1], fill=self._rgba())

    def py_circle(self, x, y, r, fill=None, aa=None):
        S = self.S
        cx, cy, rr = x * S, y * S, r * S
        if rr <= 0:
            return
        box = [round(cx - rr), round(cy - rr), round(cx + rr), round(cy + rr)]
        col = self._rgba()
        is_fill = True if fill is None else bool(fill)
        if is_fill:
            self.draw.ellipse(box, fill=col)
        else:
            wd = max(1, int(round(S)))
            self.draw.ellipse(box, outline=col, width=wd)

    def py_line(self, x1, y1, x2, y2, aa=None):
        S = self.S
        wd = max(1, int(round(S)))
        self.draw.line([round(x1 * S), round(y1 * S), round(x2 * S), round(y2 * S)], fill=self._rgba(), width=wd)

    def py_triangle(self, pts):
        S = self.S
        if len(pts) < 6:
            return
        # gfx.triangle passes a Lua array, with the first x coordinate at 1.
        xy = [(round(float(pts[i]) * S), round(float(pts[i + 1]) * S)) for i in range(1, len(pts), 2)]
        self.draw.polygon(xy, fill=self._rgba())

    # ------------------------------------------------------------------ fonts / text
    def _pick_font_file(self, face, flags):
        face_l = (face or 'Segoe UI').lower()
        fl = (flags or '').lower()
        table = FONT_FILES.get(face_l)
        if table is None:
            for k in FONT_FILES:
                if k in face_l or face_l in k:
                    table = FONT_FILES[k]
                    break
        if table is None:
            table = FONT_FILES['segoe ui']
        key = ''
        if 'b' in fl:
            key += 'b'
        if 'i' in fl:
            key += 'i'
        fn = table.get(key) or table.get('') or 'segoeui.ttf'
        return os.path.join(FONT_DIR, fn)

    def py_setfont(self, *args):
        # gfx_setfont(idx, face, size, flags)
        face = args[1] if len(args) > 1 else 'Segoe UI'
        size = args[2] if len(args) > 2 else 12
        flags = args[3] if len(args) > 3 else ''
        if isinstance(flags, (int, float)):
            flags = ''.join(chr(int(flags) >> shift & 255) for shift in range(0, 32, 8))
        face = face or 'Segoe UI'
        flags = flags or ''
        key = (str(face).lower(), str(flags).lower(), int(round(float(size) * self.S)))
        if key == self.font_key and self.font is not None:
            return
        path = self._pick_font_file(face, flags)
        if not os.path.exists(path):
            path = next((p for p in ['/System/Library/Fonts/Helvetica.ttc',
                '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'] if os.path.exists(p)), None)
        self.font = ImageFont.truetype(path, max(1, key[2])) if path else ImageFont.load_default(size=max(1,key[2]))
        self.font_key = key
        self.font_px = key[2]

    def _font(self):
        if self.font is None:
            self.py_setfont(0, 'Segoe UI', 12, '')
        return self.font

    def py_measure(self, s):
        f = self._font()
        w = f.getlength(s)
        asc, desc = f.getmetrics()
        return (w / self.S, (asc + desc) / self.S)

    def py_measurechar(self, c):
        return self.py_measure(chr(c) if isinstance(c, int) else c)

    def py_drawstr(self, s, flags=None, right=None, bottom=None):
        if s is None:
            return
        s = str(s)
        f = self._font()
        g = self.rt.globals()
        gx = float(g.gfx.x or 0)
        gy = float(g.gfx.y or 0)
        S = self.S
        w, h = self.py_measure(s)
        x, y = gx, gy
        fl = int(flags or 0)
        if fl:
            rx = float(right) if right is not None else gx
            by = float(bottom) if bottom is not None else gy
            if fl & 1:
                x = rx - w / 2
            elif fl & 2:
                x = rx - w
            if fl & 4:
                y = by - h / 2
            elif fl & 8:
                y = by - h
        self.draw.text((x * S, y * S), s, font=f, fill=self._rgba(), anchor='la')
        g.gfx.x = x + w
        g.gfx.y = y

    # ------------------------------------------------------------------ images
    def py_loadimg(self, slot, path):
        p = str(path)
        if not os.path.isabs(p):
            p = os.path.join(ROOT, p)
        if not os.path.exists(p):
            # try relative to lua dir
            alt = os.path.join(os.path.dirname(self.lua_path), os.path.basename(p))
            if os.path.exists(alt):
                p = alt
            else:
                return -1
        im = Image.open(p).convert('RGBA')
        self.images[int(slot)] = im
        return int(slot)

    def py_blit(self, *a):
        # gfx_blit(source, scale, rotation, srcx, srcy, srcw, srch, destx, desty, destw, desth)
        slot = int(a[0])
        if slot in self.buffers:
            x,y,w,h,dx,dy,dw,dh = [round(v*self.S) for v in a[3:11]]
            part = self.buffers[slot].crop((x,y,x+w,y+h))
            self.target.paste(part.resize((dw,dh),Image.Resampling.BILINEAR),(dx,dy))
            return
        im = self.images.get(slot)
        if im is None:
            return
        S = self.S
        sw_img, sh_img = im.size
        srcx = float(a[3]) if len(a) > 3 and a[3] is not None else 0.0
        srcy = float(a[4]) if len(a) > 4 and a[4] is not None else 0.0
        srcw = float(a[5]) if len(a) > 5 and a[5] is not None else float(sw_img)
        srch = float(a[6]) if len(a) > 6 and a[6] is not None else float(sh_img)
        dx = float(a[7]) if len(a) > 7 and a[7] is not None else float(self.rt.globals().gfx_x or 0)
        dy = float(a[8]) if len(a) > 8 and a[8] is not None else float(self.rt.globals().gfx_y or 0)
        dw = float(a[9]) if len(a) > 9 and a[9] is not None else srcw
        dh = float(a[10]) if len(a) > 10 and a[10] is not None else srch
        tw, th = max(1, round(dw * S)), max(1, round(dh * S))
        key = (slot, round(srcx, 2), round(srcy, 2), round(srcw, 2), round(srch, 2), tw, th)
        tile = self.blit_cache.get(key)
        if tile is None:
            box = (int(round(srcx)), int(round(srcy)), int(round(srcx + srcw)), int(round(srcy + srch)))
            crop = im.crop(box)
            tile = crop.resize((tw, th), Image.LANCZOS)
            self.blit_cache[key] = tile
        px, py = round(dx * S), round(dy * S)
        # clip to canvas
        x0, y0 = max(0, px), max(0, py)
        x1, y1 = min(self.target.width, px + tw), min(self.target.height, py + th)
        if x1 <= x0 or y1 <= y0:
            return
        sub = tile.crop((x0 - px, y0 - py, x1 - px, y1 - py))
        self.target.paste(sub, (x0, y0), sub)

    # ------------------------------------------------------------------ driver
    def set_state(self, **kw):
        for k, v in kw.items():
            self.H[k] = v
        g = self.rt.globals()
        g.gfx.mouse_x = int(self.H.mx)
        g.gfx.mouse_y = int(self.H.my)
        g.gfx.mouse_cap = int(self.H.cap)

    def step(self, dt=1.0 / 45.0):
        # advance mock clock, invoke deferred loop once
        self.H.time = float(self.H.time) + dt
        g = self.rt.globals()
        fn = g._defer
        if fn is None:
            return
        g.gfx.mouse_x = int(self.H.mx)
        g.gfx.mouse_y = int(self.H.my)
        g.gfx.mouse_cap = int(self.H.cap)
        fn()

    def run(self, frames, dt=1.0 / 45.0, auto_pos=True):
        for _ in range(frames):
            if auto_pos and int(self.H.ps) in (1, 5):
                self.H.pos = float(self.H.pos) + dt
            self.step(dt)

    def snap(self, path=None, scale_out=1):
        im = self.img
        if self.S != scale_out:
            im = im.resize((self.win_w * scale_out, self.win_h * scale_out), Image.LANCZOS)
        out = im.convert('RGB')
        if path:
            out.save(path)
        return out

    def click(self, x, y):
        """simulate hover + press + release on logical coords; returns recorded clicks count"""
        self.set_state(mx=x, my=y, cap=0); self.step()
        self.set_state(mx=x, my=y, cap=1); self.step()
        self.set_state(mx=x, my=y, cap=0); self.step()
