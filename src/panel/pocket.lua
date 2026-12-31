-- The folded transport and the full transport keep one set of logical
-- controls. Move whole hit rectangles, including their wheel and drag ranges.
do
  function fit:wrapRibbon(w,h)
    return (w<620 and h>=168) or h>=self:pocketHeight(w)
  end
  local function shortRow(w,h,folded)
    local seam=floor(w*.59)
    -- Snap the last 97 source pixels (wings and their margin) once. The
    -- focused timer, recording mark and FIND share only the area to the left.
    local edge=floor(seam*416/513+.5)
    if not folded then
      return {{0,0,416,28,0,0,edge,h},{416,0,97,28,edge,0,seam-edge,h},
        {592,0,334,28,seam,0,w-seam,h}}
    end
    -- The timer needs at least one pixel per stroke even with the deck
    -- folded. Use the space between it and FIND without moving the wings.
    local clock=floor(seam*.5)
    local mark=floor(seam*.60)
    return {{0,0,190,28,0,0,clock,h},{190,0,74,28,clock,0,mark-clock,h},
      {264,0,152,28,mark,0,edge-mark,h},{416,0,97,28,edge,0,seam-edge,h},
      {592,0,334,28,seam,0,w-seam,h}}
  end
  function fit:pocketLayout(w,h)
    self.tempoWidth=99
    local parts=self.parts
    local rack=self.rackH>0 and parts[#parts]
    local split=parts[1][3]==513
    self.thinBar=not split and w<635
    if split and not self.mcp then
      parts[2][1],parts[2][3]=583,343
    end
    if self.focused and self.thinBar and not self.mcp then
      self.parts=shortRow(w,parts[1][8],true)
      self.parts[#self.parts+1]=rack
    end
    if self.focused or not self.tabW then return end
    local available=rack and self:pocketHeight(w) or h
    -- The small instrument has its own layout. Preserve the lower page's
    -- boundary, and use the shorter header only when the second row costs
    -- more room than the transport can spare.
    local two=split or self:wrapRibbon(w,h)
    local top=two and 2*min(self:ribbonRow(w),max(18,(available-130)//2))
                  or clamp(w//31,20,28)
    self.thinBar=not two and w<635
    if two then
      local start=self.mcp and 519 or 583
      self.parts={{0,0,513,28,0,0,w,top//2},{start,0,926-start,28,0,top//2,w,top//2}}
    elseif self.thinBar and not self.mcp then
      self.parts=shortRow(w,top,false)
    else
      self.parts={{0,0,926,28,0,0,w,top}}
    end
    -- Allow breathing room when the dock is a little too short to open a
    -- page. Stretching just the beat lamps or the artwork distorts both.
    local gap=not rack and max(0,(available-self:pocketHeight(w))//8) or 0
    local body=available-top-3*gap
    -- A shallow bottom docker has room for a row of modules instead of a
    -- second tier. Use the same stereo meter with its tabs when it fits.
    local row=w>=672 and h<205 and w>=body*4.4 and not rack
    local wide=row and w>=900 and w>=body*6
    local meter=row and (wide or body>=112)
    self.strip=not row and body<134
    self.noMeter=self.strip or (row and not meter)
    self.nano=(self.strip and body<115) or (row and body<83)
    if self.noMeter then work.scope:close();work:wet() end
    local bottom=row and 0 or self.strip and clamp(floor(body*.265),19,30) or clamp(floor(body*.405+.5),55,120)
    local upper=body-bottom
    local band=row and floor(w*(wide and .52 or .70)) or w
    local cut=max(179,floor(band*.514+.5))
    local right=band-cut
    self.slim=w<490 or upper<100 or cut<242
    self.compactSeek=self.nano or upper<99
    self.coverHidden=true
    local function put(sx,sy,sw,sh,x,y,dw,dh)
      self.parts[#self.parts+1]={sx,sy,sw,sh,x,top+y+gap+(y>=upper and gap or 0),dw,dh}
    end

    -- One illustration on the LCD. Keep the five transport keys together.
    if self.nano then
      -- At the minimum height the time, bar, tempo and meter share one
      -- baseline. Scrubbing uses the whole width below the transport.
      local seek=clamp(upper//6,10,15)
      local read=(upper-seek)//2
      local keyH=upper-seek-read
      local bar=clamp(cut//3,57,84)
      local tap=max(39,right//4)
      local bpm=clamp(right-tap-48,73,max(156,right//2))
      self.tempoWidth=bpm-1
      put(226,47,210,29,1,1,cut-bar-2,read-2)
      put(346,76,84,32,cut-bar,1,bar-2,read-2)
      put(560,39,99,31,cut+1,1,bpm-1,read-2)
      put(560,122,106,40,cut+bpm+2,1,tap-2,read-2)
      put(736,33,70,18,cut+bpm+tap+2,1,right-bpm-tap-4,read-2)
      put(220,120,224,44,0,read,cut,keyH)
      put(677,78,233,26,cut+1,read,right-2,keyH)
      put(674,122,240,40,0,upper-seek,band,seek)
    else
      local art=min(112,floor(cut*.35),max(28,floor(upper*.77)))
      -- Leave five full transport targets even on the 340-point rail.
      if self.classicPortrait then art=min(art,cut-128) end
      local face=clamp(floor(138*art/upper+.5),48,112)
      put(220,28,224,138,0,0,cut-art,upper)
      put(444+(112-face)//2,28,face,138,cut-art,0,art,upper)
      -- Tempo and tap share the first line. The pulse keys, workflow and
      -- scrub lane each have a separate row and hit area.
      local bpm=clamp(floor(right*.55),88,right-53)
      -- Reserve 38 pixels for the 9px APPLY stamp beside the hundredths.
      if self.classicPortrait then bpm=max(99,bpm) end
      self.tempoWidth=bpm-4
      local tempo=max(17,floor(upper*.265))
      local seek=self.compactSeek and 14 or max(19,floor(upper*.215))
      local workflow=max(20,floor(upper*.25))
      local beat=upper-tempo-seek-workflow
      put(560,39,99,31,cut+3,2,bpm-4,tempo-2)
      put(560,122,106,40,cut+bpm+1,2,right-bpm-4,tempo-2)
      if self.classicPortrait then
        put(671,32,247,42,cut+1,tempo+1,right-3,beat-1)
        put(675,79,236,24,cut+1,tempo+beat,right-3,workflow)
      else
        put(671,30,247,45,cut+1,tempo+1,right-3,beat-1)
        put(671,76,247,30,cut+1,tempo+beat,right-3,workflow)
      end
      put(671,119,247,45,cut+1,upper-seek,right-3,seek)
    end

    if self.strip then
      -- A low docker can fit one full-width channel row. No hidden VU
      -- pages receive clicks while the channel occupies that space.
      local title=floor(w*.39)
      local keys=floor(w*.31)
      put(662,172,251,24,1,upper+1,title-1,bottom-2)
      put(663,197,190,24,title,upper+1,keys,bottom-2)
      put(663,222,205,23,title+keys,upper+1,w-title-keys-1,bottom-2)
    else
      local x,y,span,depth=0,upper,cut,bottom
      local cx,cy,cw,ch=cut,upper,right,bottom
      if row then
        x,y,span,depth=band,0,w-band,body
        cx,cy,cw,ch=x,y,span,depth
        if wide then
          span=span//2
          cx,cw=cx+span,cw-span
        elseif meter then
          depth=body//2
          cy,ch=depth,body-depth
        end
      end
      if not self.noMeter then
        self.meter=280
        -- Reserve three complete 5x7 labels (OUT / 20 / HLD) at the
        -- destination size, even before the projection is opened.
        self.scopeMin=math.ceil(66*(self.meter-6)/(span-4))
        -- Reclaim the baked margins inside each LCD, never the page below.
        -- Keep the meter and its right rim on the same vertical scale.
        local sy,sh=166,94
        if self.classicPortrait then
          sy,sh=167,84
          -- LOOP, MARK and USER need 30 backing pixels at 1x for a 9px
          -- stamp, two units of padding and a three-unit gutter. Share
          -- the rest between VU and FX; FAV keeps the middle pitch.
          local long=max(45,math.ceil(30*(self.meter-6)/(span-4))+5)
          local short=(272-3*long-43)//2
          self.lcdTabs={222,222+short,222+short+long,494-2*long-short,494-2*long,494-long,494}
        end
        put(220,sy,self.meter-6,sh,x,y,span-4,depth)
        put(650,sy,6,sh,x+span-4,y,4,depth)
      end
      if self.classicPortrait then
        put(660,171,256,74,cx,cy,cw,ch)
      else
        put(656,166,270,94,cx,cy,cw,ch)
      end
    end
    if rack then
      rack[6],rack[8]=top+body,h-top-body
      self.parts[#self.parts+1]=rack
    end
  end
  -- Use the same height for the auto-fold check, the workspace threshold
  -- and the actual blit. A 105-point page must really get all 105 points.
  function fit:pocketHeight(w,currentHeight)
    local head=2*self:ribbonRow(w)
    local body=clamp(floor(232*w/672+.5),137,232)
    local h=currentHeight or floor((self.hh or 0)/(self.ratio or 1)+.5)
    if not onMac and w>=340 and w<720 and h>w and h>=560 and not self.findAll then
      -- Leave at least the original minimum usable workspace. Never grow with excess screen height.
      local spare=h-head-math.ceil(self.stackMin*w/max(480,w))
      local target=min(238,floor(w*.20+119+.5),max(163,163+floor((h-720)*.24+.5)))
      body=max(body,min(spare,target))
    end
    return head+body
  end

  -- The narrow header can carry one hint in place of the title. The clock
  -- never disappears on hover. Longer explanations use the usual delay.
  function fit:hintWidth(x,y,w)
    if self.legends then
      local start=self:point(x,y)
      local last=self:point(x+w-1,y)
      if last>start then return min(w,floor((last-start)*7/(9*self.ratio))) end
    end
    return w
  end

  -- Defer small inscriptions only. The original 5x7 strokes are stamped
  -- directly on the final surface, without re-sampling the letters twice.
  function fit:letter(s,x,y,w,h,size,color,align,plain)
    if not self.legends or y>=260 or GFX.dest~=self.slot then return false end
    if s=="" then return true end
    local cx,cy=x+w*.5,y+h*.5
    for i=1,#self.parts do
      local p=self.parts[i]
      if cx>=p[1] and cx<p[1]+p[3] and cy>=p[2] and cy<p[2]+p[4] then
        if p.portrait then return true end
        local a,b=max(x,p[1]),min(x+w,p[1]+p[3])
        local sx,sy=p[7]/p[3],p[8]/p[4]
        local l=p[5]+floor((a-p[1])*sx+.5)
        local r=p[5]+floor((b-p[1])*sx+.5)
        self.legends[#self.legends+1]={s,l,p[6]+(cy-p[2])*sy,r-l,max(h*sy,10*self.ratio),
          floor(size*self.ratio+.5),color,align or .5,plain}
        break
      end
    end
    return true
  end
  function fit:capLabel(text,b,pressed,color,size)
    local d=pressed and 1 or 0
    if self:letter(text,b.x+2+d,b.y+d,b.w-4,b.h,size or 10,color) then return end
    px_c(text,b.x+floor(b.w/2)+d,b.y+6+d,1,color)
  end
  function fit:printLegends()
    for _,v in ipairs(self.legends) do
      local s,x,y,w,h,size,c,align,plain=table.unpack(v)
      local printed=not plain and self.legend(s,x,y,w,h,size,c,align)
      if not printed and w>=5 then
        local face=onMac and "PingFang SC" or (s:find("[\128-\255]") and "Microsoft YaHei UI" or "Segoe UI")
        GFX.setfont(12,face,min(floor(h+.5),floor(size*1.35+.5)),string.byte("b"))
        local tw,th=GFX.measurestr(s)
        if tw>w then
          local lo,hi=0,min(utf8.len(s) or 0,w)
          while lo<hi do
            local mid=(lo+hi+1)//2
            if GFX.measurestr(s:sub(1,utf8.offset(s,mid+1)-1).."…")<=w then lo=mid else hi=mid-1 end
          end
          s=s:sub(1,utf8.offset(s,lo+1)-1).."…"
          tw=GFX.measurestr(s)
        end
        if tw<=w then
          GFX.set(c[1],c[2],c[3],1)
          GFX.x,GFX.y=x+floor((w-tw)*align+.5),floor(y-th*.5+.5)
          GFX.drawstr(s)
        end
      end
    end
    self.legends=nil
  end
end
