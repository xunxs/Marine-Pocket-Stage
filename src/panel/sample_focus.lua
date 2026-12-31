-- Expanded Samples shares the same folder tree, scroll state and audition
-- as the small browser. Keep the artwork pixel-aligned and typeset names
-- at the destination resolution, including fractional scaling and Retina.
-- Give these helpers their own scope outside the panel chunk's local limit.
;(function()
local sampleSync=work.sampleSync
local ns="MarinePocketStage4"
local function accent() return night.on and PINK or RASPBERRY end
local function soft() return night.on and night.soft or C(74,81,127) end
local function primary() return night.on and night.frost or C(54,43,78) end
local function detailSize(self) return focus.sizes[self.sampleSize]-2 end
local function label(self,str,x,y,w,h,sz,c,align,bold,role,compact,filter)
  if not str or w<5 then return end
  local list=self.rackText or {}
  self.rackText=list
  list[#list+1]={str,x,y,w,h,sz,c,align,bold,role,compact,filter}
  return list[#list]
end
local function shorten(s,width,caret)
  -- Keep both ends of a filename (especially pitch, extension, take number).
  local n=utf8.len(s)
  if not n then return "..." end
  -- A query needs the caret and its neighbours, even in the middle of
  -- a UTF-8 name. The editor stores a byte offset before its inserted bar.
  if caret then
    local pos=(utf8.len(s,1,caret) or 0)+1
    local lo,hi,best=1,n-1,"|"
    while lo<=hi do
      local k=(lo+hi)//2
      local first=clamp(pos-k//2,1,n-k+1)
      local part=(first>1 and "..." or "")..
        s:sub(utf8.offset(s,first),utf8.offset(s,first+k)-1)..
        (first+k<=n and "..." or "")
      if GFX.measurestr(part)<=width then lo=k+1;best=part else hi=k-1 end
    end
    return best
  end
  local lo,hi,best=1,n-1,"..."
  while lo<=hi do
    local k=(lo+hi)//2
    local tail=min(k-1,28,max(5,floor(k*.4)))
    -- Only the start byte is wanted. Some Lua versions also return an end byte.
    local suffix=utf8.offset(s,n-tail+1)
    local part=s:sub(1,utf8.offset(s,k-tail+1)-1).."..."..s:sub(suffix)
    if GFX.measurestr(part)<=width then lo=k+1;best=part else hi=k-1 end
  end
  return best
end
-- Front-panel legends share the deck font. Stamp at device resolution,
-- fitting whole glyphs only. Names and editable text keep the OS font.
-- Cache only the fixed glyph geometry at the current dock scale. No
-- project names, search strings or off-screen surfaces are retained.
local stamps={}
local function stamp(font,g,d,dy,filter)
  local runs={}
  -- In compact capitals, keep the upright stems and the gap between
  -- characters. Ordinary rounding would fuse some 5-column glyphs at 8/7.
  local grid=filter and g.w==5 and (
    d>7 and d<=9 and {0,2,3,4,5,6} or d==10 and {0,2,3,4,5,7})
  for _,v in ipairs(g.runs) do
    local a,b=(v[1]*d+3)//7,(v[2]*dy+3)//7
    local right=((v[1]+v[3])*d+3)//7
    if grid then a,right=grid[v[1]+1],grid[v[1]+v[3]+1] end
    runs[#runs+1]={a,b,right-a,((v[2]+1)*dy+3)//7-b}
  end
  font[g]=runs
  return runs
end
-- Optical sizes for the portrait sample browser. Do not rescale the
-- 5 x 7 face into uneven columns on the narrowest keys.
local sampleInk=C(44,39,72)
local sampleFace={
  ["i"]=parse_pattern("11/11/00/00/11/11/11/11/11/11/11"),
  ["n"]=parse_pattern("000000/000000/000000/111110/111111/110011/110011/110011/110011/110011/110011"),
  ["f"]=parse_pattern("00111/01111/01100/11111/11111/01100/01100/01100/01100/01100/01100"),
  ["d"]=parse_pattern("00011/00011/00011/01111/11111/11011/11011/11011/11011/11111/01111"),
  ["s"]=parse_pattern("000000/000000/000000/011111/111111/110000/011110/001111/000011/111111/111110"),
  ["/"]=parse_pattern("000011/000011/000110/000110/001100/001100/001100/011000/011000/110000/110000"),
  [">"]=parse_pattern("110000/111000/011100/001110/000111/000011/000111/001110/011100/111000/110000"),
  ["<"]=parse_pattern("000011/000111/001110/011100/111000/110000/111000/011100/001110/000111/000011"),
  [":"]=parse_pattern("00/00/11/11/00/00/00/11/11/00/00"),
  ["%"]=parse_pattern("01100011/11110011/11110110/01100110/00001100/00011000/00110000/01100110/01101111/11001111/11000110"),
  ["#"]=parse_pattern("0010010/0010010/1111111/1111111/0010010/0010010/0010010/1111111/1111111/0010010/0010010"),
  ["A"]=parse_pattern("0111110/1111111/1100011/1100011/1100011/1111111/1100011/1100011/1100011/1100011/1100011"),
  ["B"]=parse_pattern("111110/111111/110011/110011/110011/111110/110011/110011/110011/111111/111110"),
  ["C"]=parse_pattern("0111110/1111111/1100011/1100000/1100000/1100000/1100000/1100000/1100011/1111111/0111110"),
  ["D"]=parse_pattern("1111100/1111110/1100111/1100011/1100011/1100011/1100011/1100011/1100111/1111110/1111100"),
  ["E"]=parse_pattern("111111/111111/110000/110000/110000/111110/110000/110000/110000/111111/111111"),
  ["F"]=parse_pattern("111111/111111/110000/110000/110000/111110/110000/110000/110000/110000/110000"),
  ["G"]=parse_pattern("0111110/1111111/1100011/1100000/1100000/1101111/1101111/1100011/1100011/1111111/0111110"),
  ["H"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1111111/1100011/1100011/1100011/1100011/1100011"),
  ["I"]=parse_pattern("1111/0110/0110/0110/0110/0110/0110/0110/0110/0110/1111"),
  ["J"]=parse_pattern("001111/001111/000011/000011/000011/000011/000011/000011/110011/111111/011110"),
  ["K"]=parse_pattern("1100011/1100011/1100110/1101100/1111000/1110000/1111000/1101100/1100110/1100011/1100011"),
  ["L"]=parse_pattern("11000/11000/11000/11000/11000/11000/11000/11000/11000/11111/11111"),
  ["M"]=parse_pattern("11000011/11000011/11100111/11100111/11011011/11011011/11000011/11000011/11000011/11000011/11000011"),
  ["N"]=parse_pattern("1100011/1100011/1110011/1110011/1101011/1101011/1101011/1100111/1100111/1100011/1100011"),
  ["O"]=parse_pattern("0111110/1111111/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1111111/0111110"),
  ["P"]=parse_pattern("1111110/1111111/1100011/1100011/1100011/1111110/1100000/1100000/1100000/1100000/1100000"),
  ["Q"]=parse_pattern("0111110/1111111/1100011/1100011/1100011/1100011/1100011/1101011/1100111/1111110/0111101"),
  ["R"]=parse_pattern("1111110/1111111/1100011/1100011/1100011/1111110/1101100/1100110/1100110/1100011/1100011"),
  ["S"]=parse_pattern("011111/111111/110000/110000/111000/011110/000111/000011/000011/111111/111110"),
  ["T"]=parse_pattern("111111/111111/001100/001100/001100/001100/001100/001100/001100/001100/001100"),
  ["U"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1111111/0111110"),
  ["V"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1100011/0110110/0110110/0110110/0011100/0001000"),
  ["W"]=parse_pattern("11000011/11000011/11000011/11000011/11011011/11011011/11111111/11100111/11100111/11000011/11000011"),
  ["X"]=parse_pattern("1100011/1100011/0110110/0110110/0011100/0011100/0011100/0110110/0110110/1100011/1100011"),
  ["Y"]=parse_pattern("11000011/11000011/11000011/01100110/01100110/00111100/00011000/00011000/00011000/00011000/00011000"),
  ["Z"]=parse_pattern("1111111/1111111/0000011/0000110/0001100/0011000/0110000/1100000/1100000/1111111/1111111"),
  ["0"]=parse_pattern("0111110/1111111/1100011/1100011/1100111/1101011/1110011/1100011/1100011/1111111/0111110"),
  ["1"]=parse_pattern("00110/01110/11110/00110/00110/00110/00110/00110/00110/11111/11111"),
  ["2"]=parse_pattern("0111110/1111111/1100011/0000011/0000110/0001100/0011000/0110000/1100000/1111111/1111111"),
  ["3"]=parse_pattern("1111110/1111111/0000011/0000011/0011110/0011110/0000011/0000011/0000011/1111111/1111110"),
  ["4"]=parse_pattern("0000110/0001110/0001110/0011110/0110110/0110110/1100110/1111111/1111111/0000110/0000110"),
  ["5"]=parse_pattern("1111111/1111111/1100000/1100000/1111110/1111111/0000011/0000011/1100011/1111111/0111110"),
  ["6"]=parse_pattern("0011110/0111110/1100000/1100000/1111110/1111111/1100011/1100011/1100011/1111111/0111110"),
  ["7"]=parse_pattern("1111111/1111111/0000011/0000011/0000110/0000110/0001100/0001100/0011000/0011000/0011000"),
  ["8"]=parse_pattern("0111110/1111111/1100011/1100011/0111110/0111110/1100011/1100011/1100011/1111111/0111110"),
  ["9"]=parse_pattern("0111110/1111111/1100011/1100011/1100011/1111111/0111111/0000011/0000011/0111110/0111100"),
  [" "]=parse_pattern("000/000/000/000/000/000/000/000/000/000/000"),
  ["+"]=parse_pattern("000000/000000/001100/001100/111111/111111/001100/001100/001100/000000/000000"),
  ["-"]=parse_pattern("0000/0000/0000/0000/0000/1111/1111/0000/0000/0000/0000"),
  ["."]=parse_pattern("00/00/00/00/00/00/00/00/00/11/11"),
}
local function sampleLegend(s,x,y,width,height,want,c,align)
  if want<9 or height<want+2 then return false end
  local unit=want/11
  local span=0
  for j=1,#s do
    local g=sampleFace[s:sub(j,j)]
    if not g then return false end
    span=span+floor(g.w*unit+.5)
  end
  local count=#s-1
  local space=min(floor(2*unit*count+.5),floor(width-3*unit)-span)
  if space<count then
    if span+count>floor(width+.5)-(s=="dB" and 0 or 1) then return false end
    space=count
  end
  local left=floor(x+(width-span-space)*(align or .5)+.5)
  local top=floor(y-want/2+.5)
  local box=GFX.rect
  local pen=left
  GFX.set(c[1],c[2],c[3],1)
  for j=1,#s do
    local g=sampleFace[s:sub(j,j)]
    local slot=g[want]
    local size=floor(g.w*unit+.5)
    if not slot then
      slot={}
      g[want]=slot
      local column={}
      for _,v in ipairs(g.runs) do
        local a,b=floor(v[1]*size/g.w+.5),floor(v[2]*unit+.5)
        local right=floor((v[1]+v[3])*size/g.w+.5)
        local bottom=floor((v[2]+1)*unit+.5)
        local previous=column[a]
        if previous and previous[2]+previous[4]==b and previous[3]==right-a then
          previous[4]=bottom-previous[2]
        else
          local part={a,b,right-a,bottom-b}
          column[a]=part
          slot[#slot+1]=part
        end
      end
    end
    local gx=pen+floor((j-1)*space/max(1,count)+.5)
    for k=1,#slot do
      local v=slot[k]
      box(gx+v[1],top+v[2],v[3],v[4])
    end
    pen=pen+size
  end
  return true
end
local function legend(s,x,y,width,height,want,c,align,filter,rail)
  if #s==0 or #s>23 then return false end
  if filter and sampleLegend(s,x,y,width,height,want,c,align) then return true end
  local n=-1
  for i=1,#s do
    local g=GR[s:sub(i,i)]
    if not g then return false end
    n=n+g.w+1
  end
  -- A narrow sample filter can keep its full cap height while the
  -- columns fit the key. All edges still land on physical pixels.
  local room=filter and max(width-3*fit.ratio,n) or width
  local d=min(want,floor(height-3),floor(min(width,room)*7/n))
  -- At narrow dock widths the native 5x7 stamp stays legible where
  -- rounding a larger system font would truncate even a short tab name.
  if d<7 then return false end
  if not filter and d<9 then d=7 end
  -- Six ink columns and one clear column at the smallest expanded step.
  if filter and d==8 then d=room>=math.ceil(n*7/6) and 49/6 or 7 end
  local dy=filter and min(want,floor(height-4*fit.ratio),floor(d*1.6)) or d
  if rail then dy=min(floor(height-5),floor(12*fit.ratio+.5)) end
  local left=floor(x+(width-n*d/7)*(align or .5)+.5)
  local top=floor(y-dy/2+.5)
  local slot=rail and (dy*256+d) or not filter and d or -(dy*256+d)
  local font=stamps[slot]
  if not font then font={};stamps[slot]=font end
  GFX.set(c[1],c[2],c[3],1)
  local advance=0
  local box=GFX.rect
  for i=1,#s do
    local g=GR[s:sub(i,i)]
    local gx=left+(advance*d+3)//7
    local runs=font[g] or stamp(font,g,d,dy,filter)
    for k=1,#runs do
      local v=runs[k]
      box(gx+v[1],top+v[2],v[3],v[4])
    end
    advance=advance+g.w+1
  end
  return true
end
fit.legend=legend
local tinyTab={TRACKS="TRK",["FX RACK"]="FX",ROUTING="I/O",SAMPLES="SMP"}
function work:drawRackText()
  if not self.rackText then return end
  local fontSize=self.rackFontSize or focus.sizes[self.sampleSize or 2]
  local viewport=fit.parts[#fit.parts]
  local zoom=viewport[8]/viewport[4]
  local mainH,smallH=floor(10.2*zoom+.5),max(9,floor(8.6*zoom+.5))
  if fit.sideTabs then mainH,smallH=floor(12*zoom+.5),floor(10*zoom+.5) end
  if stamps.scale~=mainH then stamps={scale=mainH} end
  local last
  for _,a in ipairs(self.rackText) do
    local s,x,y,w,h,sz,c,align,bold=table.unpack(a,1,9)
    local bar=fit.sideTabs and y>=fit.sideTabs[2] and fit.sideTabs
    local p=bar or fit.navPart and y<296 and fit.navPart or viewport
    local sx,sy=p[7]/p[3],p[8]/p[4]
    local role=a[10]
    local nav=role=="tab" and y<265
    if nav and not bar and fit.pocket and fit.ww/fit.ratio<680 then
      s=tinyTab[s] or s
    end
    local main=role=="pad" or role=="key" or nav
    local lcd=sz==0 or role and role~="dropName" and role~="readout" and self.singlePage
    local height=main and mainH or smallH
    if a[12] then height=floor(11*fit.ratio+.5) end
    if bar then
      -- Fit the four legends as a set. Text alone gets an inset, so the
      -- entire key (including the padding) still accepts a click.
      local cap=bar[3]<432 and 11 or 12
      local pad=bar[3]<368 and 4 or 6
      x,w=x+pad,w-2*pad
      height=floor(cap*sy+.5)
    elseif nav and fit.rackW<1120 then height=smallH end
    if fit.navPart and p==viewport and (y<p[2]-1 or y+h>p[2]+p[4]+1) then
      -- Text is drawn in physical coordinates, after the clipped blit.
    elseif role~="drop" and role~="dropName" and y<(self.singlePage and 292 or 285) and
        (self.resultLeft and x+w>self.resultLeft or self.cargo and self.cargo.moved) then
      -- The drop target temporarily owns the top line.
    elseif fit.sideTabs and not bar and not a[12] and #s<=20 and (lcd or role=="readout") and
      (sampleLegend(s,p[5]+(x-p[1])*sx,p[6]+(y-p[2]+h*.5)*sy,w*sx,h*sy,floor(11*fit.ratio+.5),c,sz==0 and .5 or align)
       or sampleLegend(s,p[5]+(x-p[1])*sx,p[6]+(y-p[2]+h*.5)*sy,w*sx,h*sy,floor(10*fit.ratio+.5),c,sz==0 and .5 or align)
       or sampleLegend(s,p[5]+(x-p[1])*sx,p[6]+(y-p[2]+h*.5)*sy,w*sx,h*sy,floor(9*fit.ratio+.5),c,sz==0 and .5 or align)) then
      -- Caption already stamped in its own box, independent of the user's name font.
    elseif not (lcd and legend(s,p[5]+(x-p[1])*sx,p[6]+(y-p[2]+h*.5)*sy,
        w*sx,h*sy,max(9,height),c,sz==0 and .5 or align,a[12],bar)) then
      if sz==0 then sz=14;align=.5 end
      local pxSize=floor(sz*sy+.5)
      -- At low heights avoid scaling names, search fields and readouts
      -- down twice. The actual row still bounds the final font.
      if not bar and (role=="dropName" or self.sampleMini or (fit.sideTabs or fit.pocket and fit.findAll) and sy<fit.ratio) then
        -- Short portrait rows compress the dock, but each size choice
        -- must still change the name. The row height remains the limit.
        local readable=(a.nameFloor or ((sz>=18 or role=="dropName") and 14 or 12))*fit.ratio
        pxSize=max(pxSize,floor(min(h*sy-2,readable)+.5))
      end
      local face=onMac and "PingFang SC" or unicode(s) and "Microsoft YaHei UI" or "Segoe UI"
      local slot=sz==fontSize and (bold and 7 or 6)
        or sz==fontSize-2 and (bold and 11 or 10) or (bold and 9 or 8)
      local key=face..pxSize.."/"..slot
      if key~=last then
        GFX.setfont(slot,face,pxSize,bold and string.byte("b") or 0)
        last=key
      end
      local tw,th=GFX.measurestr(s)
      if a[11] and tw>w*sx then
        s=a[11]
        tw,th=GFX.measurestr(s)
      end
      local minSize=sx<.85 and 9 or 11
      if role and role~="dropName" and tw>w*sx and pxSize>minSize then
        -- Hinting rounds glyph widths independently. Recheck readouts
        -- after fitting before falling back to an ellipsis.
        local adjusted=pxSize
        repeat
          adjusted=max(minSize,min(adjusted-1,floor(adjusted*w*sx/tw)))
          GFX.setfont(slot,face,adjusted,bold and string.byte("b") or 0)
          tw,th=GFX.measurestr(s)
        until role~="readout" or tw<=w*sx or adjusted==minSize
        last=nil
      end
      if tw>w*sx then
        if a.nameTip and self.hover==a.nameTip then self.hover=a.nameTip.." / "..s end
        s=shorten(s,w*sx,a.caret)
        tw=GFX.measurestr(s)
      end
      GFX.x=floor(p[5]+(x-p[1])*sx+(align or 0)*(w*sx-tw)+.5)
      GFX.y=floor(p[6]+(y-p[2]+h*.5)*sy-th*.5+.5)
      GFX.set(c[1],c[2],c[3],1)
      GFX.drawstr(s)
    end
  end
end

-- Draw drag feedback at the same resolution as the list. The action
-- keeps its pixel lettering and the filename keeps its case and suffix.
function work:dropBanner(line,name,ready)
  local x=self.resultLeft or 10
  local w=fit.parts[#fit.parts][3]-10-x
  if not self.singlePage then
    rect(10,260,w,25,ready and MINT or PINK_LL)
    self:text(line.."    /    "..name,19,269,w-18,DEEP)
    return
  end
  local base=night.on and night.bg or CREAM_L
  local quiet,warn=ready=="quiet",ready=="warn"
  local ink=quiet and soft() or warn and focus.amber() or ready and focus.signal() or accent()
  local tint=quiet and PERI or warn and YELLOW or ready and MINT or PINK
  rect(x,260,w,33,mix(base,tint,night.on and .13 or .21))
  rect(x+3,266,3,19,ink)
  if #line<=23 and not unicode(line) then
    local p=fit.parts[#fit.parts]
    local height=max(9,floor((fit.sideTabs and 10 or 8.6)*p[8]/p[4]+.5))
    local span=min(w-95,15+math.ceil(px_w(line,1)*height*p[3]/(7*p[7])))
    label(self,line,x+13,262,span-14,27,14,ink,0,true,"drop")
    label(self,name,x+13+span,262,w-span-22,27,16,primary(),0,false,"dropName")
  else
    label(self,line..(name~="" and "   /   "..name or ""),x+13,262,w-22,27,15,primary(),0,true,"dropName")
  end
end

-- Hold the result in the same strip as the drop, without reserving a
-- permanent row. Restore the real controls as soon as the pointer
-- approaches them. The track list and routing controls never shift.
function work:showDropResult(title,detail,good)
  if not self.singlePage or self.activeRack then return end
  if title=="NO CHANGE" or title=="DROP CANCELLED" or title=="CANCELLED" then good="quiet" end
  self.dropResult={title=title,detail=detail or "",good=good,project=self.proj,
    expires=reaper.time_precise()+(good=="quiet" and .8 or good==true and 1.18 or 1.65)}
  -- Never replay the same result as a second tooltip when this strip closes.
  self.untilTime=0
  self.hintDetail,self.rackNext=nil,nil
end
function work:drawDropResult(now)
  self.resultLeft=nil
  local p=self.dropResult
  if not p then return end
  if now>=p.expires or p.project~=self.proj or self.cargo or self.activeRack or not self.rackWide or
      self.search or self.edit or self.scrollGrab or self.sampleSplit or
      self.y>=256 and self.y<297 or self.wheel~=0 or self.right then
    self.dropResult=nil
    return
  end
  -- On a wide dock keep all four page keys visible beside the result.
  -- Portrait already has a dedicated tab strip.
  local gs=self.pageStates.GLOBAL_SEARCH
  self.resultLeft=not fit.sideTabs and not (gs and gs.open) and
    (self.fileOpen and self.sampleNavEnd or focus.toolLeft()) or 10
  self.rackNext=0
  self:dropBanner(p.title,p.detail,p.good)
end

function focus.expandButton(self,x,y,full,hint)
  local w,h=full and 32 or 26,full and 25 or 20
  local hot=not self.cargo and self:hit(x,y,w,h,hint)
  local fg=hot and DEEP or night.on and night.frost or INDIGO
  focus.cap(x,y,w,h,hot and PINK_L or nil,hot and self.down,hot)
  local cx,cy=x+w//2,y+h//2
  for dx=-1,1,2 do for dy=-1,1,2 do
    local u=cx+(dx<0 and -6 or 2)
    local v=cy+(dy<0 and -6 or 2)
    rect(u,v+((dy<0)==full and 3 or 0),4,1,fg)
    rect(u+((dx<0)==full and 3 or 0),v,1,4,fg)
  end end
  return hot and self.left
end
local function button(self,x,y,w,h,name,hint,style,off,sz,filter)
  local hot=not off and not self.cargo and self:hit(x,y,w,h,hint)
  local a=colors[style or "light"]
  local clear=a==colors.light or off
  local key=not clear and a[1] or nil
  local ink=clear and primary() or a==colors.normal and WHITE or a[5]
  if night.on and not off and style~="missing" then
    local d=night:keys(style,hot)
    key,ink=d[1],d[5]
  end
  if filter and not night.on and clear then ink=sampleInk end
  if off then ink=mix(soft(),night.on and night.bg or CREAM_D,filter and .20 or .32) end
  local pressed=hot and self.down
  -- Inactive controls keep their footprint without the raised key or sheen.
  if off then rect(x+1,y+1,w-2,h-2,ink,.07)
  else focus.cap(x,y,w,h,key,pressed,hot) end
  if sz then
    label(self,name,x+3,y+(pressed and 1 or 0),w-6,h,sz,ink,.5,true,"key",nil,filter)
  else label(self,name,x,y+(pressed and 1 or 0),w,h,0,ink) end
  if hot then return self.left and 1 or self.right and 2 or nil end
end
-- Four engraved icons on the cartridge selector. Small docks keep the
-- same hit boxes and omit the icon before sacrificing the label.
local function navIcon(id,x,y,c)
  if id==1 then
    for i=0,2 do
      rect(x+1+i*4,y,1,11,c)
      rect(x+i*4,y+({2,6,3})[i+1],3,3,c)
    end
  elseif id==2 then
    for k=0,6,6 do
      frame(x,y+k,12,5,c)
      rect(x+2,y+k+2,4,1,c);rect(x+9,y+k+2,1,1,c)
    end
  elseif id==3 then
    rect(x,y+4,3,3,c);rect(x+2,y+5,4,1,c)
    rect(x+5,y+1,1,9,c)
    for k=0,8,8 do rect(x+5,y+k+1,5,1,c);rect(x+9,y+k,3,3,c) end
  else
    for i,v in ipairs({3,7,11,5,9,3}) do rect(x+i*2-2,y+(11-v)//2,1,v,c) end
  end
end

-- Keep the hardware bevel for the next action. Nav links, filters and
-- switches have their own silhouettes, with a full rectangular hit area.
local function flat(self,x,y,w,h,text,tip,role,on,off,sz,icon,style,filter)
  local hot=not off and not self.cargo and self:hit(x,y,w,h,tip)
  local active=on and not off
  local dim,ink=soft(),primary()
  local mark=style=="gold" and focus.amber() or style=="mint" and focus.signal() or night.on and role=="tab" and night.gold or accent()
  local bg=night.on and night.bg or CREAM_D
  local fg=active and mark or (hot or filter) and ink or dim
  if filter and not active and not off and not night.on then fg=sampleInk end
  local pressed=hot and self.down
  local nav=type(icon)=="number"
  if nav then
    if night.on and active then
      night:paintTab(x,y+1,w-1,h-2,pressed,hot)
      fg=night.warm
    else
      focus.cap(x,y+1,w-1,h-2,active and PINK or nil,pressed,hot)
      fg=active and C(54,43,78) or primary()
    end
    if style=="icons" then
      local pad=fit.sideTabs and clamp((w-95)//3,6,26) or 6
      navIcon(icon,x+pad,y+h//2-5+(pressed and 1 or 0),active and fg or night.on and ICE or glass.dayInk)
      x,w=x+pad+14,w-pad*2-14
    else x,w=x+2,w-5 end
    icon=nil
  elseif not off and (role=="pad" or role=="switch" or role=="warn") then
    local pad=role=="pad"
    local led=(role=="warn" or style=="gold") and (night.on and night.gold or YELLOW)
      or style=="mint" and MINT or (style=="rose" or pad) and PINK or MINT
    if active then
      fg=DEEP
      focus.cap(x,y,w,h,led,pressed,hot)
    else
      focus.cap(x,y,w,h,nil,pressed,hot)
      if pad then fg=hot and ink or night.on and ICE or PLUM end
    end
  elseif hot or active then
    rect(x,y,w,h,active and mark or ink,pressed and .16 or hot and .10 or .07)
  end
  if not nav and role=="tab" and active then rect(x+3,y+h-2,w-6,2,mark) end
  if icon=="pick" then
    local cx=x+w-10
    local cy=y+h//2
    for dy=0,3 do rect(cx+dy-3,cy+dy-1,7-dy*2,1,fg,.9) end
    w,icon=w-13,nil
  elseif icon=="lamp" then
    local lit=active and mark or hot and ink or night.on and night.edge or BORDER_LAV
    local cy=y+h//2
    frame(x+7,cy-4,8,8,lit)
    if active then rect(x+9,cy-2,4,4,lit) end
    x,w,icon=x+16,w-16,nil
  end
  if off then fg=mix(dim,bg,filter and .20 or .32) end
  local cy=y+h//2
  if icon=="up" then
    local cx=x+w//2
    for i=0,5 do rect(cx-i-1,cy-6+i,2,2,fg);rect(cx+i,cy-6+i,2,2,fg) end
    rect(cx-1,cy-4,2,11,fg)
  else
    if icon=="star" then
      for _,v in ipairs(starRuns[active and true or false]) do rect(x-2+v[1],cy-5+v[2],v[3],1,fg) end
    elseif icon=="clock" then
      local a=x+10
      rect(a-3,cy-5,7,1,fg);rect(a-3,cy+5,7,1,fg)
      rect(a-5,cy-3,1,7,fg);rect(a+5,cy-3,1,7,fg)
      for i=-1,1,2 do rect(a+i*4,cy-4,1,1,fg);rect(a+i*4,cy+4,1,1,fg) end
      rect(a,cy-3,1,4,fg);rect(a,cy,3,1,fg)
    elseif icon=="folder" then folderIcon(x+5,cy-4,night.on) end
    local inset=icon=="mode" and 28 or icon and (icon=="folder" and (filter and 21 or 22) or 17) or 0
    local pad=role=="tab" and 0 or 2
    label(self,text,x+inset+pad,y+(hot and self.down and 1 or 0),w-inset-pad*2,h,sz or 14,fg,icon=="mode" and 0 or .5,true,role,nil,filter)
  end
  if hot then return self.left and 1 or self.right and 2 or nil end
end
focus.flat=flat

-- A value which opens a picker uses the same recess as a text field.
-- Leave the right edge free for the disclosure mark.
function focus.picker(self,x,y,w,h,tip,allowRight,tint)
  local hot=not self.cargo and self:hit(x,y,w,h,tip)
  local ink=hot and accent() or soft()
  focus.inlay(x,y,w,h,hot and ink or nil)
  if tint then tint(x+1,y+1,w-2,h-2) end
  for i=0,3 do rect(x+w-15+i,y+h//2-1+i,7-i*2,1,ink) end
  return hot and (self.left or allowRight and self.right)
end

-- Wide browsers share the keycap, baseline, font and focus indication.
-- A page owns its filter and decides what an explicit Shift-click does.
function focus.searchField(self,target,value,placeholder,x,w,tip,off)
  local editing=self:searchEditing(target)
  local hot=not off and not self.cargo and self:hit(x,265,w,25,tip.." / RIGHT: CLEAR")
  local k=hot and (self.left and 1 or self.right and 2 or nil)
  focus.inlay(x,265,w,25,editing and accent() or hot and (night.on and ICE or INDIGO_L) or nil)
  local ink=editing and primary() or value and value~="" and primary() or soft()
  local delta=target=="samples" and self.sampleSize-2 or target=="routing_wide" and 0
    or ((self.rackFontSize or 21)-21)//3
  local inset=w>=116 and 27 or 10
  if inset>10 then
    local lamp=editing and accent() or soft()
    frame(x+8,271,9,9,lamp,1,2)
    for i=0,4 do rect(x+15+i,278+i,2,2,lamp) end
  end
  local field=label(self,self:searchDisplay(target,value,placeholder),x+inset,265,w-inset-10,25,17+2*delta,ink)
  if field and target=="samples" then
    if editing then
      field.caret=clamp(self.search.pos or #self.search.text,0,#self.search.text)
      if self.search.text=="" then field[11]="|Find..." end
    elseif not value or value=="" then field[11]="Find..." end
  end
  return k
end
local function pagePair(self,x,y,h,at,last,unit)
  focus.inlay(x,y+1,62,h-2)
  rect(x+30,y+6,1,h-12,soft(),.27)
  if flat(self,x,y,29,h,"<","PREVIOUS "..unit,"ghost",false,at==0,18)==1 then return -1 end
  if flat(self,x+33,y,29,h,">","NEXT "..unit,"ghost",false,at==last,18)==1 then return 1 end
  return 0
end
function focus.rackPager(c,self,at,last)
  return pagePair(self,c.x+c.w-focus.compactSpace-69,265,25,at,last,"PAGE")
end
function focus.listCount(at,rows,n,unit)
  if n==0 then return end
  if n>rows then return (at+1).."-"..min(at+rows,n).." / "..n end
  return n.." "..unit..((n==1 or unit=="FX") and "" or "S")
end
-- The track strip, audition level and sends use the same thumb / rail
-- visual grammar. This is paint only, mouse coordinates stay in the caller.
function focus.rail(x,cy,w,value,color,hot,center)
  local half=w//2
  local t=clamp(value,0,w)
  local start=center and half or 0
  local rim=night.on and night.edge or glass.dayEdge
  rect(x,cy-4,w,8,rim)
  rect(x+1,cy-3,w-2,6,night.on and night.bg or glass.dayRail)
  rect(x+1,cy-3,w-2,1,rim,.42)
  if center then
    rect(x+half,cy-6,1,12,rim)
    rect(x+w//4,cy-2,1,4,rim);rect(x+w-w//4,cy-2,1,4,rim)
  end
  local a,b=min(start,t),max(start,t)
  if b>a then
    rect(x+a,cy-2,b-a,4,color)
    rect(x+a,cy-2,b-a,1,WHITE,.38)
  end
  local u=x+clamp(t,3,w-3)
  local knob=hot and (night.on and WHITE or DEEP) or color
  rect(u-2,cy-6,4,12,knob);rect(u-3,cy-5,6,10,knob)
  rect(u-2,cy-5,4,1,WHITE,.7)
  rect(u-2,cy+4,4,1,DEEP,.3)
  rect(u-1,cy-2,2,4,DEEP,.48)
end

-- The wide monitor draws its grip inset from the rail ends. Grabbing that
-- grip must never unmute a sample. Both browsers use the same screen delta
-- and retain ownership until release, including between paint frames.
function work:listenControl(sx,width,hot,inset)
  if not hot or width<=0 or self.listenDrag or self.cargo or self.mixCapture then return end
  local db,auto=self.listenDB,self.listenAuto
  if self.left and self.x<=sx+width+2 then
    local p=fit.parts[fit.hover]
    if not p then return end
    local scale=p[3]/p[7]
    local thumb=clamp(floor((db+49)*width/37+.5),inset,width-inset)
    local g={part=p,slot=fit.hover,wide=self.sampleWide,page=self.page,proj=self.proj,
      focused=(GFX.getchar(65537)&2)~=0,x=GFX.mouse_x,width=width/scale,
      ww=GFX.w,hh=GFX.h,original=db,pending=self.saveListen}
    if abs(self.x-sx-thumb)>3+scale then self:setListen(-49+37*(self.x-sx)/width,auto) end
    g.start,g.value=self.listenDB,self.listenDB
    self.left,self.listenDrag,drag_mode=false,g,"listen"
  elseif self.right then self:setListen(-18,auto)
  elseif self.wheel~=0 then
    self:setListen(db+(self.wheel>0 and 1 or -1),auto)
    self.wheel=0
  end
end
function work:cancelListenDrag()
  local g=self.listenDrag
  if not g then return end
  self.listenDrag,self.rackNext,drag_mode,fit.drag=nil,nil,nil,nil
  if self.listenDB==g.value then
    self:setListen(g.original,self.listenAuto)
    self.saveListen=g.pending
  end
end
function work:listenTick(ch)
  local g=self.listenDrag
  if not g then return end
  local x,y,cap=GFX.mouse_x,GFX.mouse_y,fit:buttons()
  if ch==27 or ch==-1 or cap&2~=0 or x<0 or x>=GFX.w or y<0 or y>=GFX.h or
     g.ww~=GFX.w or g.hh~=GFX.h or
     g.focused and GFX.getchar(65537)&2==0 or fit.parts[g.slot]~=g.part or
     not self.fileOpen or self.sampleWide~=g.wide or self.page~=g.page or self.compare or
     self.listenDB~=g.value or self.proj~=g.proj or not self:same() or reaper.GetPlayState()&4~=0 then
    return self:cancelListenDrag()
  end
  local dx=x-g.x
  if abs(dx)>=2*(fit.ratio or 1) then g.moved=true end
  if g.moved then
    self:setListen(g.start+37*dx/g.width,self.listenAuto)
    g.value=self.listenDB
  end
  if cap&1==0 then self.listenDrag,drag_mode,fit.drag=nil,nil,nil end
end

local function gain(self,x,y,w)
  local m=self.compare
  if m then
    label(self,"A",x,y,22,24,0,m.token and soft() or accent())
    label(self,m.name,x+24,y,w-24,24,15,m.token and soft() or primary(),0,not m.token)
    return
  end
  local auto=self.listenAuto
  local sx,sw=x+40,w-158
  local hot=not self.cargo and self:hit(sx-4,y,sw+59,24,"PREVIEW ONLY / DRAG OR WHEEL / RIGHT: -18 DB")
  self:listenControl(sx,sw,hot,3)
  local db=self.listenDB
  local fill=floor((db+49)*sw/37+.5)
  label(self,"VOL",x,y,36,24,14,soft(),0,true,"lcd")
  focus.rail(sx,y+12,sw,fill,PINK,hot or self.listenDrag)
  label(self,db<=-49 and "MUTE" or db.." dB",sx+sw+3,y,56,24,14,primary(),.5,true,fit.sideTabs and "readout" or nil)
  if flat(self,x+w-56,y,56,24,"AUTO","PREVIEW ONLY / TAME LOUD SAMPLES","switch",auto)==1 then
    self:setListen(db,not auto)
  end
end

-- The drag lists share the resting lists' quiet scrollbar. The gutter is
-- part of the row hit area so a pointer near the edge doesn't lose a drop.
function focus.dragRail(x,y,w,h,rows,count,at)
  if count<=rows or h<10 then return 0 end
  local thumb=min(h,max(13,floor(h*rows/count+.5)))
  local top=y+floor((h-thumb)*at/(count-rows)+.5)
  focus.scroll(x+w-8,y,8,h,top,thumb)
  return 10
end

-- A wheel over these temporary rows never scrolls the source list or
-- changes the selection.
local function destinations(self,x,y,w,h,tip,source)
  local count=r.CountTracks(0)
  local rows=max(1,h//26)
  local rh=min(34,h//rows)
  local at=self.dropAt
  if not at then
    local t=self:target()
    at=t and floor(get_tr_num(t,"IP_TRACKNUMBER",1))-1-rows//2 or 0
  end
  if self:hit(x,y,w,h) and self.wheel~=0 then at=at+(self.wheel>0 and -3 or 3) end
  local last=max(0,count-rows)
  at=self:dragScroll("targets",x,y,w,rows*rh,clamp(at,0,last),last)
  self.dropAt=at
  local body=w-focus.dragRail(x,y,w,rows*rh-2,rows,count,at)
  for j=1,min(rows,count-at) do
    local t=r.GetTrack(0,at+j-1)
    local top=y+(j-1)*rh
    local hot=t~=source and not (self.cargo.nearOrigin or self.cargo.recording)
      and self:hit(x,top,w,rh,tip or "INSERT AT EDIT CURSOR")
    if hot then self.dropRow=t end
    local caution=hot and self:sendHoverBlock(self.cargo,t)
    rect(x,top,body,rh-2,hot and (caution and YELLOW or MINT) or night.on and night.key or CREAM)
    local color=get_track_color_rgb(t)
    if color then rect(x+4,top+4,4,rh-10,color) end
    label(self,string.format("%02d   %s",at+j,self:trackLabel(t)),x+14,top,body-20,rh-2,17,
          hot and DEEP or t==source and soft() or primary())
  end
  if count==0 then label(self,"NO TRACKS",x,y,w,h,16,soft(),.5) end
end

-- MATCH reports the pre-FX source RMS used for the candidate trim and the
-- separate post-FX output meter. Only the pre-FX pair feeds the gain.
local function matchDb(v)
  if v==nil then return "--" end
  if v==-math.huge or v<-200 then return "-INF" end
  return string.format("%.1f",v)
end
local function matchSigned(v)
  if v==nil then return "--" end
  if v==0 then return "0.0" end
  return string.format("%+.1f",v)
end
local function matchLines(mm,full)
  local lines={}
  if not mm then return lines end
  if not mm.available then
    return {{"MATCH N/A / UPDATE DECK",soft()},
            {"RMS "..string.format("%g",(mm.windowMs or 0)/1000).."S PRE-FX / B ONLY",soft()},
            {"NO WRITE",soft()}}
  end
  local state=mm.state or "IDLE"
  local ms=mm.usedMs or 0
  local window=ms==0 and "--" or ms<1000 and ms.."MS" or string.format("%gS",ms/1000)
  if not full then
    return {{"RMS "..window.." PRE-FX / "..state.." / NO WRITE",soft()}}
  end
  lines[#lines+1]={"RMS "..window.." PRE-FX / GATE "..mm.gateDb,soft()}
  lines[#lines+1]={"SRC A "..matchDb(mm.originalDb).." B "..matchDb(mm.candidateDb).." DB",primary()}
  lines[#lines+1]={"OUT "..matchDb(mm.outputDb).." POST-FX",soft()}
  local gain=matchSigned(mm.gainDb)
  local stateLine
  if state=="OFF" then stateLine="MATCH OFF / NO WRITE"
  elseif state=="NO CANDIDATE" then stateLine="PICK B / NO WRITE"
  elseif state=="UNAVAILABLE" then stateLine="MATCH N/A / UPDATE DECK"
  elseif gain=="--" or state=="TRIM FAILED" then stateLine=state.." / NO WRITE"
  else stateLine=state.." "..gain.." DB / NO WRITE" end
  lines[#lines+1]={stateLine,(mm.limited or state=="MEASURE FAILED" or state=="TRIM FAILED") and accent() or primary()}
  return lines
end

-- L03: SYNC / PITCH / LOOP / HALF / 2X plus the shared tempo summary. The
-- SRC button edits the per-machine manual source BPM (L02 tags) for files
-- whose tempo is unknown or wrong. Fallback always reads 原速 / ORIGINAL.
local function syncBar(self,x,y,w,m,s)
  local origin=x
  -- Fit the five existing keys between the edges of the display. Leave a
  -- slightly wider break between playback switches and rate overrides.
  local gap=w>=260 and 5 or 3
  local extra=w-200-gap*5
  local n=0
  local function key(bw,name,tip,style)
    bw=bw+(n+1)*extra//5-n*extra//5
    n=n+1
    local k=flat(self,x,y,bw,22,name,tip,"switch",style~="light",false,12,nil,style)
    x=x+bw+(n==3 and 2*gap or gap)
    return k
  end
  local k
  local fallback=self.syncOn and m and m.fallback
  k=key(43,"SYNC",fallback and ("ORIGINAL / "..(m.reason or "SYNC UNAVAILABLE")) or
    "FOLLOW PROJECT TEMPO / BEAT-ALIGNED LOOP",fallback and "gold" or self.syncOn and "rose" or "light")
  if k then self:syncToggle("sync",k==2);return true end
  k=key(47,"PITCH","PRESERVE PITCH WHEN SPEED CHANGES",self.syncPitch and "mint" or "light")
  if k then self:syncToggle("pitch",k==2);return true end
  k=key(42,"LOOP","LOOP THE PREVIEW",self.syncLoop and "mint" or "light")
  if k then self:syncToggle("loop",k==2);return true end
  k=key(40,"HALF","HALF SPEED 0.5x / RIGHT: 1x",self.syncRate==0.5 and "rose" or "light")
  if k then self:syncToggle("half",k==2);return true end
  k=key(28,"2X","DOUBLE SPEED 2x / RIGHT: 1x",self.syncRate==2 and "rose" or "light")
  if k then self:syncToggle("double",k==2);return true end
  local by=y+25
  local style=m and (m.manualBpm and "gold" or (not m.sourceBpm and "rose" or "light")) or "light"
  k=flat(self,origin,by,34,22,"SRC","SOURCE BPM: CLICK TO ENTER MANUAL / RIGHT: CLEAR MANUAL","tab",style=="gold",false,12)
  if k then
    if k==2 then self:clearSourceBpm(s) else self:editSourceBpm(s) end
    return true
  end
  local info,tag=sampleSync.describe(m)
  local tx=origin+38
  -- The normal 1.00x readout already identifies unmodified playback.
  -- Keep the actual pitch mode or fallback reason visible even at 340px.
  local p=fit.parts[#fit.parts]
  local scale=p[7]/p[3]/fit.ratio
  if self.singlePage and tag=="ORIGINAL" and w*scale<188 then tag=nil end
  local tagW=tag and max(62,math.ceil((#tag*6+4)/scale)) or 0
  local tw=w-(tx-origin)-(tag and tagW+2 or 0)
  local color=fallback and focus.amber() or (m and m.active and accent() or soft())
  label(self,info,tx,by,tw,22,12,color,0,m and m.active and true or nil)
  if tag then label(self,tag,tx+tw+2,by,tagW,22,11,soft(),1,true) end
end

-- A quiet monitor, not a simulated signal. The winged headphone only
-- occupies the idle display. The first actual sample replaces it entirely.
local function standby(cx,cy)
  local edge=PERI
  for _,d in ipairs({-1,1}) do
    local x=cx+d*15
    for i=0,2 do
      local len=13-i*3
      local y=cy-4+i*4
      rect(d<0 and x-len or x,y,len,2,edge)
      rect(d<0 and x-len+2 or x,y+2,len-2,2,edge,.68)
    end
    spr("spark",cx+d*38-3,cy-4,1,night.on and night.gold or PINK_D)
    rect(cx+d*9-1,cy-9,3,3,edge)
    rect(cx+d*11-1,cy-6,3,10,edge)
    rect(cx+d*10-2,cy+1,5,8,PINK)
  end
  rect(cx-7,cy-11,15,2,edge)
  spr("heart",cx-7,cy-3,2,PINK)
  rect(cx-5,cy-2,2,2,PINK_LL)
end

-- The browser fits the existing dock. In a tall side dock give the tree
-- the full width, with the same audition controls below it. The blit, text
-- pass and hit tests all consume this viewport in logical pixels.
local panePrefs={}
function focus.sampleLayout(self,p,width,height)
  local points=floor(p[7]/fit.ratio+.5)
  local narrow=max(480,points)
  local tall=fit.sideTabs and height or min(height,floor(p[8]*narrow/p[7]+.5))
  local stack=self.singlePage and (points<720 or fit.sideTabs) and tall>=fit.stackMin
  if self.singlePage and (points<680 or fit.sideTabs and points<720) and not stack then
    -- A fixed bottom strip keeps names at full width. Its waveform and
    -- controls sit side by side. Leave the user's splitter settings alone.
    local tiny=height<188
    local strip=tiny and 58 or 94
    local tray=not tiny and self:pageState("BASKET").open
    -- At the default text size leave three rows below the filters, two
    -- without the sync bar, and one at the very shortest dock height.
    local actual=floor(p[8]/fit.ratio+.5)
    local minimum=tiny and (actual<100 and 138 or 158) or tray and 262 or 214
    if not tiny and fit.sideTabs and not self.compare then minimum=tray and 232 or 188 end
    local listH=clamp(floor(actual*1.32+.5)-strip,minimum,tiny and 187 or fit.stackMin-strip)
    p[3],p[4]=narrow,listH+strip
    self.sampleMini,self.sampleStack,self.sampleWrap=true,strip,true
    self.sampleSplit,self.sampleGripHot=nil,nil
    self.sampleNavEnd=min(370,floor(narrow*.57))
    return 10,narrow,listH
  end
  local key,base,lo,hi,pos
  if stack then
    width,height=narrow,tall
    p[3],p[4]=width,height
    key,base,lo,hi,pos="samplePaneHeight",190,164,min(436,height-266),260+height-3-self.y
    if fit.portraitExtra then base=max(lo,base-fit.portraitExtra) end
  else
    key="samplePaneWidth"
    base=self.singlePage and focus.toolLeft() or clamp(floor(width*.265),258,390)
    -- Short docks need both filter groups on the same line.
    local listMin=self.singlePage and height>=245 and 550 or 640
    lo,hi,pos=self.singlePage and 250 or 258,min(640,width-listMin-10),self.x+3
  end
  -- A temporary clamp when docking in a smaller area never replaces the
  -- preferred size. Store a preference only once on a deliberate release.
  if panePrefs[key]==nil then panePrefs[key]=tonumber(r.GetExtState(ns,key)) or false end
  local size=clamp(floor(panePrefs[key] or base),lo,hi)
  local d=self.sampleSplit
  if d and (d.key~=key or self.down and drag_mode~="sample_split") then
    self.sampleSplit,d=nil,nil
  end
  local cross=stack and self.x or self.y-260
  local hot=not self.cargo and not drag_mode and abs(pos-size)<=5
    and cross>=10 and cross<(stack and width-10 or height-8)
  if hot and self.right then
    panePrefs[key],size=false,clamp(base,lo,hi)
    r.SetExtState(ns,key,"",true)
  elseif hot and self.left then
    d={key=key,start=pos,base=size}
    self.sampleSplit,drag_mode=d,"sample_split"
  end
  if d then
    size=clamp(floor(d.base+pos-d.start+.5),lo,hi)
    if not self.down then
      if size~=d.base then
        panePrefs[key]=size
        r.SetExtState(ns,key,tostring(size),true)
      end
      self.sampleSplit=nil
    end
  end
  if d or hot then
    self.left,self.right,self.wheel=false,false,0
    if GFX.setcursor then GFX.setcursor(stack and 32645 or 32644) end
  end
  self.sampleGripHot=d~=nil or hot
  self.sampleStack=stack and size or nil
  self.sampleWrap=stack or width-size-10<640
  self.sampleNavEnd=stack and min(370,floor(width*.57)) or size
  return stack and 10 or size,width,stack and height-size or height
end

function focus.sampleGrip(self,line)
  if self.sampleMini then return end
  if self.cargo then return end
  local hot=self.sampleGripHot
  if hot then self.hover="DRAG TO RESIZE / RIGHT RESET" end
  local p=fit.parts[#fit.parts]
  local stack=self.sampleStack
  local edge=stack and (260+p[4]-stack-3) or self.sampleLeft-3
  local center=stack and p[3]//2 or 260+(p[4]-8)//2
  local ink=self.sampleSplit and accent() or (night.on and MINT or INDIGO)
  local function stroke(a,b,w,h,c,alpha)
    if stack then rect(center+b,edge+a,h,w,c,alpha)
    else rect(edge+a,center+b,w,h,c,alpha) end
  end
  local span=(stack and p[3] or p[4]-8)//2-10
  if hot then stroke(-1,-span,2,span*2,ink,.55) end
  stroke(-2,-23,4,46,hot and ink or line,.8)
  for i=-1,1 do stroke(-1,i*6-1,2,2,hot and DEEP or ink,1) end
end

-- Twelve printed legends on the sample filters. Compile horizontal pixel
-- runs once; changing theme, moving the mouse or playing audio needs no atlas.
local padPrints={
  KICK ={"...#####...","..##...##..",".##.....##.",".#..###..#.",".#..###..#.",".##..#..##.","..##.#.##..","..#.###.#..",".##..#..##."},
  SNARE={"..#######..",".##.....##.","##.#####.##","#.........#","###########","#.#..#..#.#","#.#..#..#.#",".##..#..##.","..#######.."},
  CLAP ={".#...#...#.","..#..#..#..",".....#.....","...........","..##...##..",".####.####.","..#######..","...#####...","....###...."},
  HATS ={".....#.....","....###....","..#######..","###########",".....#.....","###########",".....#.....","....###....","...#...#..."},
  PERC ={"..##...##..",".####.####.","..##...##..","...#...#...","...##.##...","....###....",".....#.....","....#.#....","...#...#..."},
  ["808"]={"...........","###########","#....#....#","#.##.#.##.#","#....#....#","###########","#.#.#.#.#.#","###########","..........."},
  BASS ={"........##.",".......###.","......##...","..##.##....",".#####.....","##..###....",".##.###....","..####.....","...##......"},
  VOCAL={"....###....","...#.#.#...","...##.##...","...#.#.#...",".#.#####.#.",".#..###..#.","..##...##..","....###....",".....#....."},
  FX   ={"...#....#..","..###..###.","...#....#..",".....#.....","....###....","..#######..","....###....",".....#...#.","..........."},
  FOLEY={"......##.##","..##.##.##.","###.##.....","#..........","##.##.##.##","#.........#","#.#####...#","#.........#","###########"},
  SYNTH={"###########","#.#.#.#.#.#","#.#.#.#.#.#","#.#.#.#.#.#","#.........#","#.#.#.#.#.#","#.#.#.#.#.#","###########","..........."},
  OTHER={"...........","..##...##..",".####.####.","###########","###########",".#########.","..#######..","...#####...",".....#....."},
}
for name,rows in pairs(padPrints) do
  local runs={}
  for v,row in ipairs(rows) do
    for a,b in row:gmatch("()#+()") do runs[#runs+1]={a-1,v-1,b-a} end
  end
  padPrints[name]=runs
end

local padColors={PINK_L,MINT,PERI}
local function rubber(x,y,w,h,c)
  rect(x+4,y,w-8,h,c)
  rect(x+2,y+2,w-4,h-4,c)
  rect(x,y+4,w,h-8,c)
end

local function soundPad(self,x,y,w,h,cat,i,active)
  local hot=not self.cargo and self:hit(x,y,w,h,(active and "CLEAR " or "FILTER ")..cat[1].." / RIGHT CLEAR / "..cat[2])
  local held=hot and self.down
  local dark=night.on
  local tone=padColors[(i-1)//4+1]
  local ink=active and DEEP or dark and ICE or DEEP
  local face=active and (i<=4 and PINK or tone) or mix(dark and night.key or glass.dayKey,tone,dark and .12 or .38)
  local glyph=active and DEEP or dark and tone or mix(DEEP,tone,.23)
  if hot then face=mix(face,WHITE,dark and .12 or .28) end
  local lip=h>=34 and 4 or 3
  local travel=held and lip-1 or active and 1 or 0
  local top=y+travel
  local height=h-lip-1
  local shadow=active and mix(face,DEEP,.22) or mix(face,dark and night.bg or glass.dayLip,dark and .57 or .78)
  rubber(x,y,w,h,active and (dark and tone or glyph) or dark and glass.nightLip or glass.dayEdge)
  rubber(x+1,y+lip,w-2,height,shadow)
  rubber(x+1,top+1,w-2,height,hot and tone or mix(face,WHITE,dark and .25 or .72))
  rubber(x+1,top+2,w-2,height-2,face)
  if not held then glass:facet(x+1,top,w-2,height,face,active and .35 or .55) end
  rect(x+6,top+3,w-12,1,WHITE,dark and .12 or .39)
  rect(x+4,top+5,2,4,WHITE,.23)
  local scale=height>=40 and w>=51 and 2 or height>=27 and 1 or 0
  local cy=top+1+height//2
  if scale>0 then
    local gx,gy=x+(w-11*scale)//2,cy-(scale*9+15)//2
    for _,run in ipairs(padPrints[cat[1]]) do
      rect(gx+run[1]*scale,gy+run[2]*scale,run[3]*scale,scale,glyph)
    end
    cy=gy+scale*9+10
  end
  label(self,cat[1],x+3,cy-8,w-6,16,14,hot and not active and primary() or ink,.5,true,"tab")
  if active then rect(x+w//2-7,top+height-1,14,2,DEEP,.85) end
  if hot then return self.left and 1 or self.right and 2 or nil end
end

local function monitor(self,width,height,line)
  local x,y,w,h=10,260,width-16,height-8
  local inset=self.sampleStack and 4 or 36
  if self.sampleStack then y,w,h=y+height,fit.parts[#fit.parts][3]-20,self.sampleStack-8 end
  focus.pane(x,y,w,h,true)
  local c=accent()
  if self.cargo and self.cargo.kind=="SAMPLE" and self.cargo.moved then
    destinations(self,x+5,y+inset-2,w-10,h-inset-2)
    return
  end
  self.dropAt=nil
  local controls=self.sampleMini and (x+w//2+4)
  local controlW=controls and x+w-controls-7
  if controls then w=w//2-3 end
  local m=self.compare
  local s
  if m then
    s=m.token and m.candidate or m.original
    if not s then s={path=m.path,name=m.name,duration=0} end
  else s=self.sample end
  local view
  if s and not m then
    view=self:sampleSyncModel(s,self.sampleRow or {path=s.path,name=s.name})
  end
  self.syncView=view
  -- The tab strip owns the entire sidebar. Keep clip length with the clip.
  local durationText,durationInk
  local duration=view and view.effectiveDuration or s and s.duration or 0
  if m and m.token and s==m.candidate and m.plan and m.plan.ok and m.plan.mode=="sync" then
    -- The waveform includes the skipped head. The SYNC badge gives the
    -- shorter item length that APPLY writes after the source offset.
    duration=m.plan.model.effectiveDuration or duration
  end
  local shownOff=s and s.path and r.file_exists and not r.file_exists(s.path)
  if s then
    if shownOff then
      durationText,durationInk="OFFLINE",accent()
    else
      durationText,durationInk=string.format("%.2f s",duration),soft()
    end
  end
  local candOff=m and m.candidate and m.candidate.path and r.file_exists and not r.file_exists(m.candidate.path)
  -- The list can use every extra row, but the monitor should stay landscape.
  -- The narrow layout scales the two axes independently, so budget height
  -- in screen pixels and convert back to the same units as our hit boxes.
  local start,sw=x+7,w-14
  local p=fit.parts[#fit.parts]
  local waveMax=max(34,floor(sw*.56*p[7]*p[4]/(p[3]*p[8])+.5))
  local syncSlot=52
  local syncH=(not controls and view and (self.sampleStack or h>=180)) and syncSlot or 0
  local bottom=y+h-5
  local mm=m and m.match
  local report,reportH
  if mm then
    if h>=250 then report,reportH=matchLines(mm,true),62
    elseif h>=215 then report,reportH=matchLines(mm,false),18 end
  end
  if reportH then bottom=bottom-reportH end
  local tags=h>=290 and not self.scan and self.directory and not mm
  local maxBottom=y+inset+28+waveMax+28
  if tags then
    -- Reserve the sync row even before auditioning the first file. Choosing
    -- a sample must not rearrange the bank underneath the pointer.
    local space=bottom-maxBottom-syncSlot-8
    local cols=4
    local bands=#self.soundCategories//cols
    local band=max(clamp((h-200)//bands,25,37),min(space//bands,clamp(sw*11//(cols*10),48,85)))
    local gap=clamp(space-band*bands,0,6)
    bottom=min(bottom-band*bands-8-gap,maxBottom+syncSlot)
    local padY=bottom+9+gap
    -- Standby can borrow the sync controls' space. The live waveform keeps
    -- its landscape aspect and the volume fader and pads stay in place.
    if not s then waveMax=waveMax+syncSlot end
    for i,cat in ipairs(self.soundCategories) do
      local a,b=cell(start,sw+3,(i-1)%cols+1,cols)
      local active=self.fileCategory==cat[1]
      local k=soundPad(self,a,padY+(i-1)//cols*band,b,band-3,cat,i,active)
      if k then
        self.fileCategory=(k==1 and not active) and cat[1] or nil
        self:fileFilter(self.fileQuery)
        return true
      end
    end
  else bottom=min(bottom,maxBottom+syncH) end
  local sideSync=controls and view and h>=80
  if controls then gain(self,controls,y+(sideSync and 5 or (h-24)//2),controlW)
  else gain(self,x+8,bottom-24,w-16) end
  if report then
    local ry=bottom+(reportH==18 and 2 or 4)
    for i,row in ipairs(report) do
      label(self,row[1],x+12,ry+(i-1)*14,w-24,14,11,row[2],0,true)
    end
  end
  local top=y+inset
  local title=bottom-top>=(controls and 58 or 87)
  local wh=min(waveMax,bottom-top-(title and 28 or 0)-(controls and 0 or 28)-syncH)
  local status=s and not shownOff and self:previewStatus(s.path)
  local inTitle=status and title and (wh<95 or not s.wave or #s.wave==0)
  local clockX,clockW,elapsedW
  if title then
    if s then
      if sampleStar(self,s,x+5,top,26,soft()) and self.starSamples then return true end
      local isB=m and self:sameSample(m.candidate,s)
      if isB then label(self,"B",x+28,top,20,26,0,m.token and c or soft()) end
      local inset=isB and 51 or 30
      local folderTarget=m and (m.candidate or m.original) or self.sample
      local dirW=w<280 and 30 or 46
      local reserve=folderTarget and folderTarget.path and (dirW+6) or 0
      local lenW=durationText and (w<280 and not inTitle and #durationText<=6 and 53 or 65) or 0
      local useClock=wh<95 and not m and not shownOff and not status and s.wave and #s.wave>0
      elapsedW=useClock and w>=360 and 56 or 0
      label(self,s.name,x+inset,top,w-inset-8-reserve-lenW-elapsedW,26,w<280 and 13 or detailSize(self),primary(),0,true)
      if inTitle then
        label(self,status,x+w-reserve-lenW-6,top,lenW-3,26,14,status=="WAIT" and focus.amber() or accent(),1,true,"lcd")
      elseif useClock then
        -- The shallow monitor has no time band. Keep the title and DIR
        -- stationary, and use the duration slot for seek and playback.
        clockX,clockW=x+w-reserve-lenW-6,lenW-3
      else
        label(self,durationText,x+w-reserve-lenW-6,top,lenW-3,26,w<280 and 12 or 14,durationInk,1,true)
        if isB and m.token and m.plan and m.plan.ok and m.plan.mode=="sync" then
          self:hit(x+w-reserve-lenW-6,top,lenW-3,26,
            string.format("FULL B %.2fS / APPLY ITEM %.2fS",duration,m.plan.length))
        end
      end
      if reserve>0 then
        local offTarget=folderTarget.path and r.file_exists and not r.file_exists(folderTarget.path)
        local tip=offTarget and "CANDIDATE OFFLINE / OPEN SAMPLE FOLDER" or
          (m and m.candidate and "GO TO B CANDIDATE FOLDER / BACK RETURNS" or
           "GO TO SAMPLE FOLDER / BACK RETURNS")
        local k=flat(self,x+w-dirW-4,top+1,dirW,24,"DIR",tip,"ghost")
        if k==1 then self:returnSampleFolder(folderTarget);return true end
      end
    else
      label(self,"AUDITION",x+8,top,w-16,26,15,primary(),0,true,"lcd")
    end
    top=top+28
  end
  self.waveY,self.waveHeight=top,wh
  self.syncY=sideSync and y+33 or syncH>0 and (top+wh+2) or nil
  if sideSync then syncBar(self,controls,self.syncY,controlW,view,s) end
  local mid=top+wh//2
  -- Leave the shallow cue strip free of reflections behind transients.
  focus.display(start,top,sw,wh,wh<60 and "strip" or true)
  local beats=view and view.sourceBeats
  local beatGrid=beats and beats>=1 and beats<=512
  if wh>=34 then
    local grid=PERI
    for i=1,7 do
      local gx=start+i*sw//8
      if not beatGrid then
        rect(gx,top+2,1,wh-4,grid,i==4 and .13 or .055)
        local len=i%2==0 and 6 or 3
        rect(gx,top+wh-1-len,1,len,grid,.4)
      end
    end
    for i=1,3 do rect(start+2,top+i*wh//4,sw-4,1,grid,.055) end
    for _,u in ipairs({start,start+sw-1}) do
      for _,v in ipairs({top,top+wh-1}) do
        rect(u==start and u or u-6,v,7,1,grid,.7)
        rect(u,v==top and v or v-6,1,7,grid,.7)
      end
    end
  end
  local function offlineNotice()
    -- The ordinary monitor already says OFFLINE in the duration slot.
    -- A/B still needs to identify which candidate is missing.
    if shownOff and title and not m then return end
    local msg=shownOff and "SAMPLE OFFLINE" or candOff and "B CANDIDATE OFFLINE"
    if not msg then return end
    local bw=min(sw-8,170)
    local by=wh>=40 and (top+wh-20) or top+2
    rect(start+2,by,bw,18,night.on and C(62,30,38) or C(255,232,232))
    label(self,msg,start+6,by,bw-8,18,12,accent(),0,true)
  end
  if not s or not s.wave or #s.wave==0 then
    if not shownOff then offlineNotice() end
    local msg=shownOff and "SAMPLE OFFLINE" or s and "No waveform" or
      not self.directory and "Choose a library" or "Click a file to listen"
    local idle=not s and not m and wh>=65
    local empty=not s and self.directory and #self.fileRows==0
    if idle then
      standby(start+sw//2,empty and mid or mid-12)
    end
    if status and not inTitle then
      label(self,status,start+4,top,sw-8,wh,14,status=="WAIT" and YELLOW or PINK_L,.5,true,"lcd")
    elseif not empty then
      local inset=idle and 30 or 0
      label(self,msg,start+4,top+inset,sw-8,wh-inset,16,shownOff and PINK_L or ICE,.5)
    end
    if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
    return
  end
  local over=not m and self:hit(start,top,sw,wh,
    shownOff and "SAMPLE OFFLINE / RIGHT OR ESC: STOP" or "SEEK / RIGHT OR ESC: STOP")
  local hot=over and not shownOff
  if hot and self.left then self:listen(s,(self.x-start)/sw)
  elseif over and self.right then self:stopSample()
  elseif over and self.left then self:notice("SAMPLE OFFLINE") end
  local t=self:mixTime(s)
  -- Audio positions and seek fractions stay in source time. Both visible
  -- clocks use the duration at audition speed, including the B side in SYNC.
  local progress=s.duration and s.duration>0 and clamp((t or (self.samplePos or 0)*.001)/s.duration,0,1) or 0
  local position=(hot and clamp((self.x-start)/sw,0,1) or progress)*duration
  if clockX then
    -- With only one slot, keep the total readable during playback.
    -- Only a deliberate hover temporarily replaces it with the cue.
    local live=elapsedW>0 and self.playingFile==s.path and self.samplePos~=nil
    local text,ink=durationText,durationInk
    if hot or live then
      local cueInk=hot and accent() or focus.signal()
      if elapsedW>0 then
        label(self,string.format("%.2f  /",position),clockX-elapsedW,top-28,elapsedW,26,14,cueInk,1,true,"readout")
      else
        text,ink=string.format("%.2f s",position),cueInk
      end
    end
    label(self,text,clockX,top-28,clockW,26,w<280 and 12 or 14,ink,1,true,"readout")
  end
  -- Contiguous peak bins keep the silhouette readable at fractional zoom.
  -- Keep the maximum of every interval, including short transients.
  local bars=min(#s.wave,sw)
  local full=MINT
  -- Reserve the two readout margins progressively so the signal doesn't
  -- suddenly shrink when the time and preview labels come into view.
  local amplitude=max(wh-40,min(wh-6,55))
  rect(start,mid,sw,1,full,.38)
  local col,bh,ink=0
  for i=0,bars do
    local peak=0
    if i<bars then
      for j=1+i*#s.wave//bars,(i+1)*#s.wave//bars do peak=max(peak,s.wave[j]) end
    end
    local nextH=i<bars and max(1,floor(sqrt(peak)*amplitude+.5))
    local nextInk=i<bars*progress and PINK or full
    -- Adjacent bins of equal height share a fill and two one-pixel edges.
    if nextH~=bh or nextInk~=ink then
      local edge=i*sw//bars
      if bh then
        local y0=mid-bh//2
        focus.waveSpan(start+col,y0,edge-col,bh,ink)
      end
      col,bh,ink=edge,nextH,nextInk
    end
  end
  -- Source beat grid (quarter notes) for checking beat alignment by eye.
  -- Keep the time and playback labels clear as the playhead crosses them.
  local readout=wh>=95 and 20 or 0
  local plotY,plotH=top+readout,wh-readout
  if beatGrid then
    local perBar=view.beatsPerBar
    for k=1,floor(beats+1e-6)-1 do
      local tx=start+floor(k/beats*(sw-1))
      local bar=perBar and perBar>0 and abs(k/perBar-floor(k/perBar+.5))<1e-6
      -- At high tempos the individual beats may land on adjacent pixels.
      if bar or sw/beats>=6 then
        rect(tx,plotY,1,plotH,bar and WHITE or full,bar and .34 or .15)
        rect(tx,top+wh-5,1,4,bar and WHITE or full,.6)
      end
    end
  end
  local tip=hot and clamp(floor(self.x),start,start+sw-1)
  if tip then
    -- Separate the pink cue from played peaks without dimming the playhead.
    local edge=max(start,tip-1)
    rect(edge,plotY,min(start+sw,tip+2)-edge,plotH,night.bg,.46)
  end
  if self.playingFile or t then
    local cursor=start+floor(progress*(sw-2))
    local shadow=max(cursor-1,start)
    rect(shadow,plotY+1,min(start+sw,cursor+3)-shadow,plotH-2,night.bg,.44)
    rect(cursor,plotY+1,2,plotH-2,WHITE)
    if wh>=40 then
      local grip=clamp(cursor-3,start,start+sw-8)
      rect(grip,plotY+1,8,2,WHITE);rect(grip,top+wh-3,8,2,WHITE)
    end
  end
  if tip then
    rect(tip,plotY,1,plotH,PINK)
    if plotH>=26 then rect(clamp(tip-2,start,start+sw-5),plotY,5,2,PINK) end
  end
  offlineNotice()
  if readout>0 and not shownOff then
    label(self,string.format("%.2f s",position),start+6,top,sw-12,20,14,hot and PINK_L or ICE)
    local live=self.syncPlaying and not self.syncPlaying.startPos
    local state=status or m and "TRACK LEVEL" or live and (self.syncPlaying.beatLoop and "SYNC LOOP" or "PLAYING") or "PREVIEW"
    local ink=status and (status=="WAIT" and YELLOW or PINK_L) or (live or t) and MINT or ICE
    label(self,state,start+6,top,sw-12,20,14,ink,1,true,"lcd")
  elseif status and not inTitle then
    rect(start+1,top+1,sw-2,wh-2,night.bg,.72)
    label(self,status,start+4,top,sw-8,wh,14,status=="WAIT" and YELLOW or PINK_L,.5,true,"lcd")
  end
  if syncH>0 then syncBar(self,start,self.syncY,sw,view,s) end
end
focus.label,focus.accent,focus.primary,focus.soft=label,accent,primary,soft
focus.button,focus.destinations=button,destinations
function focus.shelfHeight(height) return clamp(height-140,48,66) end
local function matchReadout(m)
  local mm=m and m.match
  if not mm then return nil end
  if not mm.available then return "N/A",soft() end
  if mm.state=="TRIM FAILED" or mm.state=="MEASURE FAILED" then return "FAIL",accent() end
  if not mm.on then return "OFF",soft() end
  if not m.candidate then return "PICK B",soft() end
  if mm.gainDb==nil then return "--",soft() end
  local gain=mm.gainDb
  local text=gain==0 and "0.0 DB" or string.format("%+.1f DB",gain)
  -- Emphasize only when that trim is actually riding the sounding B Trial.
  local riding=m.token and mm.appliedDb==gain
  return text,riding and accent() or primary()
end
-- The shelf and the list use the same origin, including drag hit testing.
function focus.shelfY(self,height)
  if self.sampleMini and height<188 then return 356 end
  local packed=self.sampleMini and fit.sideTabs and not self.compare
  local top=packed and 356 or self.sampleStack and 386 or self.sampleWrap and 356 or 326
  return top+(height>=188 and (self.compare or self.sampleTools) and 33 or 0)
end
local function compareBar(self,x,w,y)
  local m=self.compare
  local u=x+6
  local function key(bw,name,tip,on,off)
    local k=flat(self,u,y,bw,26,name,tip,"switch",on,off,14)
    u=u+bw+4
    return k
  end
  local mm=m.match
  if key(w<560 and 58 or 72,"MATCH","MATCH CANDIDATE LEVEL",mm and mm.on and mm.available)==1 then self:toggleMatch();return true end
  if key(w<560 and 32 or 43,"A","ORIGINAL ITEM",not m.token)==1 then self:originalMix();return true end
  local b=key(w<560 and 32 or 43,"B","LAST CANDIDATE / RIGHT: FOLDER",m.token,not m.candidate)
  if b==1 then self:auditionMix(m.candidate);return true end
  if b==2 then self:returnSampleFolder(m.candidate);return true end
  local text,color=matchReadout(m)
  local meter=w<560 and 55 or 80
  if text then label(self,text,u,y,meter-2,26,13,color,.5,true) end
  u=u+meter
  local name,tip,status,kind=self:compareModeInfo(m)
  local strategy,bw=u,w<560 and 62 or 88
  local k=key(bw,name,tip,m.mode~="keep")
  if k then self:cycleCompareMode(k==2 and -1 or 1);return true end
  if m.mode=="transient" and not m.transientJob and self.shift and self.wheel~=0 and
    not self.cargo and not self.scrollGrab and not self.mixCapture and not self.sampleSplit and
    (GFX.mouse_cap&3)==0 and self:hit(strategy,y,bw,26) then
    local step=self.wheel>0 and 1 or -1
    self.wheel=0
    self:nudgeTransient(step)
    return true
  end
  local sx,sy,sw=u,y,x+w-u-186
  if self.sampleStack then sx,sy,sw=x+268,y-32,w-276 end
  local apply,compact="REPLACE THIS TAKE ONLY"
  if m.plan and m.plan.ok and m.plan.mode=="transient" then
    apply="APPLY "..m.plan.badge
    if sw<241 then self:hit(sx,sy,sw,26,status) end
  elseif m.plan and m.plan.ok and m.plan.mode=="sync" then
    local length=string.format("%.2fS",m.plan.length)
    apply="APPLY ITEM "..length.." / "..m.plan.badge
    if sw<241 then
      self:hit(sx,sy,sw,26,status)
      local loop=m.loop and " / LOOP" or m.loopBlocked and " / HELD" or ""
      compact=(sw>=138 and "ITEM " or "")..length..(sw>=103 and loop or "")
    end
  end
  label(self,status,sx,sy,sw,26,13,kind=="bad" and accent() or soft(),0,true,nil,compact)
  if button(self,x+w-177,y,88,26,"APPLY",apply,"gold",not m.token or m.transientJob,15)==1 then
    self:applyMix();return true
  end
  if flat(self,x+w-86,y,80,26,"CANCEL","RESTORE ORIGINAL / ESC","ghost")==1 then self:cancelMix();return true end
end
local function portraitSamples(self)
  return self.singlePage and fit.ww and fit.hh and fit.hh>fit.ww
end
local function changeSize(self,step,key)
  if not key or self.cargo or self.scrollGrab or self.sampleSplit or drag_mode then return end
  local nextSize=key==2 and 2 or clamp(self.sampleSize+step,1,#focus.sizes)
  if nextSize==self.sampleSize then return end
  self.sampleSize=nextSize
  r.SetExtState(ns,"sampleSize",tostring(nextSize),true)
  self.rackNext=nil
  self.keepSample=true
end
local function tools(self,x,w,y,direct)
  local u=x+6
  local function item(bw,text,tip,on)
    if w<490 then bw=bw-4 end
    local k=flat(self,u,y,bw,26,text,tip,"tab",on,false,14)
    u=u+bw+6
    return k
  end
  if item(76,"LOCATE","FIND SELECTED ITEM SOURCE")==1 then self:locateItem();return true end
  if item(65,"MEDIA","OPEN MEDIA EXPLORER")==1 then self:media(self.sample and self.sample.path or self.directory);return true end
  if item(69,"PROJ","PROJECT MEDIA / COLLECT, CHECK OR RELINK")==1 then self:projectMediaMenu();return true end
  local _,_,_,unk=self:metaLabels()
  local k=item(64,unk,"INCLUDE UNKNOWN TAGS / RIGHT RESET",self.metaUnknown==false)
  if k then self:metaButtonAction("unknown",k==2);return true end
  if direct then
    -- REFRESH keeps its old target. The size controls stay beside search.
    local span=w<490 and 80 or 88
    label(self,"SIZE "..self.sampleSize.."/"..#focus.sizes,u,y,span-6,26,14,soft(),.5,true,"readout")
    u=u+span
  else
    for i=-1,1,2 do
      k=item(38,i<0 and "A-" or "A+","TEXT SIZE / RIGHT RESET")
      changeSize(self,i,k)
    end
  end
  if item(84,"REFRESH","REFRESH CURRENT LIBRARY")==1 then self:fileAction("pick",true);return true end
end

local function breadcrumbs(self,x,space,dir,y,filter)
  local home=self.libraryHome
  local k=flat(self,x,y,108,26,"LIBRARIES","BROWSE ALL LIBRARIES / RIGHT: REFRESH","tab",home,false,14,"folder",nil,filter)
  if k then self:fileAction(k==2 and "pick" or "libraries",k==2);return true end
  if flat(self,x+111,y,31,26,"+","REGISTER A SAMPLE FOLDER","switch",false,false,21,nil,nil,filter)==1 then
    self:openLibrary();return true
  end
  if not dir or home and not self.returnSearch then return end
  local back=self.returnSearch
  if flat(self,x+146,y,back and 51 or 27,26,back and "BACK" or "UP","BACK TO RESULTS OR PARENT","ghost",false,false,13,not back and "up",nil,filter)==1 then
    self:fileAction("up");return true
  end
  local first=not self.fileDeep and self.fileRows[self.offsets[3]+1]
  local pi=first and first.parentIndex
  local parent=pi and self.fileRows[pi]
  local path=parent and parent.path or dir
  local root=self.libraryRoot or dir
  local entry=self:libraryFor(root)
  local title=entry and entry.name or root:match("([^/\\]+)[/\\]$") or root
  local crumbs={{name=title,path=root}}
  local leaf=root
  for segment,sep in path:sub(#root+1):gmatch("([^/\\]+)([/\\])") do
    leaf=leaf..segment..sep
    crumbs[#crumbs+1]={name=segment,path=leaf}
  end
  local u=x+(back and 199 or 175)
  local room=x+space-u
  local count=#crumbs
  local visible=min(count,max(1,room//76))
  for i=count-visible+1,count do
    local v=crumbs[i]
    local bw=(x+space-u)//(count-i+1)
    local last=i==count
    local title=(i==count-visible+1 and i>1 and "... / " or "")..v.name
    if last and self.rootClosed and not self.fileDeep then title="+ "..title end
    local hot=not self.cargo and self:hit(u,y,bw-2,26,v.path.." / RIGHT: CHOOSE PATH")
    if hot then rect(u,y,bw-2,26,soft(),.13) end
    label(self,title,u+3,y,bw-(last and 6 or 15),26,15,last and primary() or soft(),0,last)
    if not last then label(self,"/",u+bw-11,y,11,26,15,soft()) end
    if hot and self.right then self:fileAction("path");return true end
    if hot and self.left then
      if not last or parent and self.fileDeep then self:fileFolder(v.path)
      elseif self.fileDeep then self:fileAction("path")
      else self:toggleFolder(parent,pi) end
      return true
    end
    u=u+bw
  end
end
function focus.header(self,x,w,height,ink,dim,line,stripe)
  self.rackText={}
  if monitor(self,x,height,line) then return true end
  local dir=self.directory
  local locked=not dir or self.scan~=nil
  local stack=self.sampleStack
  local tight=w<830
  local tall=height>=188
  -- In a shallow window the separate tab strip releases the left half of
  -- the search line for the path. Keep comparison status on its own line.
  local packed=self.sampleMini and fit.sideTabs and tall and not self.compare
  local pathY=stack and not packed and 295 or 265
  local rowY=pathY+30
  local twoLines=self.sampleWrap and not (self.sampleMini and not tall)
  local mixY=twoLines and rowY+30 or rowY
  local m=self.compare
  local tray=focus.shelfY(self,height)
  rect(x+2,262,w-4,31,stripe)
  focus.marquee(x+2,w-4)
  rect(x+4,tray-3,w-8,1,line)
  local clear=self.fileQuery~="" or self.fileType or self.fileKind or self.fileCategory or self:metaFilterActive()
  local edge=x+w-6-focus.compactSpace
  local below=packed or self.sampleWrap and not stack
  local search=min(floor(w*.4),edge-x-(below and 270 or tight and 416 or 515))
  local sx=stack and not packed and (fit.sideTabs and x+6 or self.sampleNavEnd) or edge-search
  search=edge-sx
  -- Keep the search and clear targets separate from a fixed size pair.
  -- In a shallow side dock share the line with the path. BACK needs
  -- 24 more points than UP. Keep a usable editor after Clear appears.
  local portrait=portraitSamples(self)
  local sizeW=stack and clamp(w//14,36,42) or 33
  local span=2*sizeW+10
  if portrait and packed then
    sx=max(x+(self.returnSearch and 260 or 236),min(sx,edge-span-148))
    search=edge-sx
  end
  local direct=portrait and search>=span+104
  -- This frame's row count and font travel together. A press schedules
  -- the resized list without clearing the frame under the pointer.
  self.rackFontSize=focus.sizes[self.sampleSize]
  if tall and (m or self.sampleTools) then
    rect(x+4,tray-36,w-8,1,line)
    if m then
      if compareBar(self,x,w,tray-32) then return true end
    elseif tools(self,x,w,tray-32,direct) then return true end
  end
  -- The page controls sit by the range counter, outside the search editor.
  self.samplePageEdge,self.samplePageY=(self.sampleWrap and edge or sx)-4,below and mixY or pathY
  self.sampleCountEdge=self.samplePageEdge-(#self.fileRows>self.sampleRows and 72 or stack and 0 or 8)
  -- Preserve the last breadcrumb. A six-digit range can fall back to its
  -- first row and total without changing the paging targets.
  local statusW=min(134,max(82,self.sampleCountEdge-x-(self.returnSearch and 255 or 231)))
  self.sampleStatusW=statusW
  self.sampleTaskX=nil
  local room=below and sx-x or self.sampleCountEdge-x-statusW
  local filter=self.singlePage and stack and fit.sideTabs and twoLines
  if breadcrumbs(self,x+5,room-7,dir,pathY,filter) then return true end
  local fieldEnd=edge-(direct and span or 0)
  local sw=fieldEnd-sx-(clear and 32 or 0)
  local k=focus.searchField(self,"samples",self.fileQuery,self.libraryHome and "Search all libraries..." or "Find samples...",sx,sw,"SEARCH / SHIFT: DIALOG",locked)
  if k then
    if k==2 then self:fileFilter("")
    elseif self.shift then self:fileAction("find")
    else
      self:searchStart("samples",self.fileQuery or "",{
        apply=function(v) self:fileFilter(v) end,
        move=function(dir) self:stepSampleDir(dir) end,
      })
    end
    return true
  end
  if clear and flat(self,fieldEnd-28,265,28,25,"X","CLEAR SEARCH AND FILTERS","ghost")==1 then
    self:fileAction("clear");return true
  end
  if direct then
    local hint="TEXT SIZE "..self.sampleSize.."/"..#focus.sizes.." / RIGHT RESET"
    for i=-1,1,2 do
      local bx=i<0 and fieldEnd+6 or edge-sizeW
      k=button(self,bx,265,sizeW,25,i<0 and "A-" or "A+",hint,"light")
      changeSize(self,i,k)
    end
  end
  local u=x+5
  -- Both lines share column centres. Keep the fourth key clear of KEEP
  -- above and leave the short dock room for its page counter below.
  local aligned=twoLines and tight
  local extra=aligned and clamp((w-460)//4,0,17) or 0
  local function column(i,bw)
    if not aligned then return bw end
    local base=i==2 and 76 or i==1 and 62 or i==3 and 57 or 62
    if filter then
      if i==2 then base=79 elseif i==3 then base=66 elseif i==4 then base=56 end
    end
    return base+extra-(packed and 6 or 0)
  end
  local index=0
  local function tab(bw,text,tip,on,icon,off)
    if fit.rectW<926 and icon then icon=nil end
    index=index+1
    bw=column(index,twoLines and bw+12 or bw)
    if aligned and index==3 then rect(u-2,rowY+6,1,14,line,.62) end
    local key=flat(self,u,rowY,bw,26,text,tip,"tab",on,off,tight and 12 or 14,icon,nil,filter)
    u=u+bw+(aligned and 3 or 2)
    return key
  end
  k=tab(tight and 45 or 61,"FAV","STARRED SAMPLES / RIGHT: FOLDERS",self.starSamples,"star")
  if k then
    if k==1 and not locked then self:favoriteSamples() else self:sampleMenu(false) end
    self.rackNext=nil;return true
  end
  if tab(tight and 64 or 85,"RECENT","RECENT FILES AND FOLDERS",false,"clock",#self.recent==0)==1 then
    self:sampleMenu(true);self.rackNext=nil;return true
  end
  k=tab(tight and 52 or 74,self.fileCategory or "SOUND","FILTER SOUND / RIGHT RESET",self.fileCategory,not tight and "pick" or nil,locked)
  if k then self:fileAction("category",k==2);return true end
  k=tab(tight and 41 or 60,self.fileKind or self.fileType or "TYPE","LOOP / ONE SHOT / FORMAT / RIGHT RESET",self.fileKind or self.fileType,not tight and "pick" or nil,locked)
  if k then self:fileAction("type",k==2);return true end
  if twoLines then u=x+5 else rect(u+4,rowY+4,1,18,line);u=u+10 end
  index=0
  local function toggle(bw,name,tip,on,pick)
    index=index+1
    bw=column(index,twoLines and bw+10 or bw)
    if aligned and index==2 then rect(u-2,mixY+6,1,14,line,.62) end
    local k=flat(self,u,mixY,bw,26,name,tip,"tab",on,false,tight and 12 or 14,
      pick and not tight and not on and "pick" or nil,nil,filter)
    u=u+bw+3
    return k
  end
  if tall and toggle(tight and 52 or 79,"IN MIX",m and "END COMPARISON" or "COMPARE ON SELECTED ITEM",m)==1 then
    if m then self:cancelMix() else self.sampleTools=nil;self:startMix() end
    return true
  end
  local bpm,key,bars=self:metaLabels()
  local function meta(bw,name,field,on)
    local k=toggle(bw,name,field:upper().." FILTER / RIGHT CLEAR",on,true)
    if k then self:metaButtonAction(field,k==2);return true end
  end
  if meta(tight and 65 or 87,bpm,"bpm",self:metaBpmActive()) or
     meta(tight and 37 or 51,key,"key",self.metaKey) or
     meta(tight and 43 or 59,bars,"bars",self.metaBars) then return true end
  if tall and not m then
    local hint=direct and "MORE / LOCATE, MEDIA, PROJECT, TAGS, REFRESH" or "MORE / MEDIA, TEXT SIZE, UNKNOWN TAGS, REFRESH"
    k=flat(self,u,mixY,32,26,"...",hint,"tab",self.sampleTools or self.metaUnknown==false,false,18,nil,nil,filter)
    if k then self.sampleTools=not self.sampleTools;self.rackNext=nil;return true end
  end
  if not tall then return end
  -- Preserve one stable pair of basket targets in every audition mode.
  local start=x+w-(tight and 173 or 206)
  local tail=u+(m and 0 or 36)
  if below then
    self.sampleStatusW=min(statusW,max(0,self.sampleCountEdge-tail))
  elseif twoLines or start-tail>=74 then
    self.sampleTaskX,self.sampleTaskY=tail,mixY
    self.sampleTaskEnd=twoLines and edge-5 or start-9
  end
  if not self.sampleWrap and start-u>206 then
    local selected=self:selectedAudioName()
    if selected then
      self.sampleTaskX=nil
      label(self,"A   /   "..selected,u+40,295,start-u-48,26,14,soft())
    end
  end
  u=start
  local function basket(bw,name,tip,style,off)
    local keep=name=="+ KEEP"
    if tight then bw=keep and 68 or 95 end
    local k=button(self,u,rowY,bw,26,name,tip,keep and not off and "mint" or style,off,tight and 13 or 15,filter)
    u=u+bw+4
    return k==1
  end
  return ui.draw(self,"BASKET",{x=x,w=w,height=height,line=line,stripe=stripe,key=basket,
                                keyX=10,keyW=fit.rackW-14})
end
function focus.pages(self,edge,at,last,rows,n)
  return pagePair(self,self.samplePageEdge-68,self.samplePageY,26,at,last,"ROWS")
end
function focus.range(self,at,rows,n)
  local badge=self:sampleIndexBadge(n) or self.searchBusy and "SCAN  "..n
  -- The empty list already owns its loading message. Once there are
  -- results, leave the count beside the arrows throughout SAVE and CHECK.
  if n==0 and not (self.fileDeep and not self.searchBusy) then return end
  local bw=self.sampleStatusW
  local x,y=self.sampleCountEdge-bw,self.samplePageY
  local count=focus.listCount(at,rows,n,"ITEM")
  local compact=n>rows and (at+1)..(bw>=110 and " / " or "/")..n or nil
  local compactBadge=badge and (badge:match("^STALE") or badge:match("LIMIT"))
  local ink=soft()
  if badge then
    local warning=badge:find("STALE",1,true) or badge:find("LIMIT",1,true)
    local taskInk=warning and focus.amber() or soft()
    -- A damaged index can already have rows while it is being rebuilt.
    local st=self.sampleIdx
    local recovery=st and st.event=="cache" and (badge=="CACHE REBUILT" or st.idx and st.idx.build)
    local tx=self.sampleTaskX
    local separate=count and tx and self.sampleTaskEnd-tx>=65 and (not warning or self.sampleTaskEnd-tx>=106)
    if fit.sideTabs and badge:match("^STALE") and not self.cargo then
      local edge=separate and self.sampleTaskEnd or self.sampleCountEdge
      local width=separate and min(142,edge-tx) or bw
      self:hit(edge-width,separate and self.sampleTaskY or y,width,26,"INDEX CHANGED / RIGHT CLICK LIBRARIES TO REFRESH")
    end
    if separate then
      label(self,badge,tx,self.sampleTaskY,self.sampleTaskEnd-tx,26,13,taskInk,1,false,"readout",compactBadge)
    elseif not count or warning or recovery or self.searchBusy or self:hit(x,y,bw,26,badge) then
      count,compact,ink=badge,compactBadge,taskInk
    end
  end
  label(self,count,x,y,bw-3,26,14,ink,1,false,"readout",compact)
end
local function sampleName(self,s,x,y,w,h,sz,ink,bold,tip)
  local a=label(self,s,x,y,w,h,sz,ink,0,bold)
  if a and fit.sideTabs then
    if portraitSamples(self) then a.nameFloor=12+2*((sz-focus.sizes[1])//3) end
    if tip and self.x>=x and self.x<x+w then a.nameTip=tip end
  end
end
function focus.list(self,x,w,top,available,at,rh,rows,ink,dim,line,stripe)
  local n=#self.fileRows
  local dark=night.on
  local sz=self.rackFontSize or focus.sizes[self.sampleSize]
  if n==0 then
    local settled=self.fileDeep and not self.searchBusy
    local badge=not settled and self:sampleIndexBadge(0)
    local idx=self.sampleIdx and self.sampleIdx.idx
    local text=self.scan and not self.fileDeep and "Reading folder..." or
        (idx and idx.limited and not self.starSamples and not self.searchBusy) and
          ("Index limited: "..tostring(idx.limitReason or "rows").." / partial results, right-click LIBRARIES to refresh") or
        badge or self.searchBusy and "Searching subfolders..." or
        self.starSamples and #self.starPaths==0 and "Use the star beside a sample to save it here" or
        self.rootClosed and not self.fileDeep and "Click the folder path above to expand" or
        settled and "No matches" or "No audio files in this folder"
    local cy=top+available//2
    if not self.directory or self.libraryHome and #self.libraries==0 then
      local bh=min(36,available)
      if button(self,x+w//2-97,cy-bh//2,194,bh,"+ ADD LIBRARY","CHOOSE A FOLDER","mint",false,17)==1 then
        self:fileFolder();self.rackNext=nil
      end
    elseif text=="No matches" and available>=53 then
      label(self,text,x+8,cy-24,w-16,23,17,primary(),.5,true)
      label(self,"Use X to clear search and filters",x+8,cy+1,w-16,21,15,soft(),.5)
    else label(self,text,x+10,cy-14,w-20,28,17,soft(),.5) end
    return
  end
  local right=x+w-(n>rows and 16 or 0)
  local metaW=min(118,max(92,floor(w*.17)))
  -- Filtering by pad already names the category above the list.
  local infoWidth=self.sampleWrap and 10 or self.fileCategory and 81 or 153
  for i=at+1,min(n,at+rows) do
    local row=self.fileRows[i]
    local y=top+(i-at-1)*rh
    local cy=y+rh//2
    local active=self.sample and row.path==self.sample.path
    local playing=self.playingFile==row.path or self.compare and self.compare.token and self:sameSample(self.compare.candidate,row)
    local indent=self.fileDeep and 0 or min(8,row.depth or 0)*14
    local metaX=not row.dir and (right-infoWidth-metaW-4) or nil
    local overMeta=metaX and self.x>=metaX and self.x<metaX+metaW and self.y>=y and self.y<y+rh
    local tip=row.library and (row.disabled and "LIBRARY DISABLED / RIGHT: OPTIONS" or
      row.offline and "EMPTY OR OFFLINE / RIGHT: OPTIONS" or "OPEN LIBRARY / RIGHT: OPTIONS") or
      row.dir and (row.open and "FOLD" or "EXPAND").." / RIGHT: OPEN FOLDER" or
      overMeta and "EDIT TAGS / RIGHT: CLEAR OR UNDO" or
      self.fileDeep and "PLAY / DRAG: INSERT / RIGHT: REVEAL IN FOLDER" or "PLAY / DRAG: INSERT"
    local hot=not self.scrollGrab and not self.cargo and self:hit(x+3,y,right-x-6,rh,tip)
    if active and not row.dir or hot then
      focus.rowTint(x+3,y,right-x-6,rh-1,active and not row.dir,hot)
    elseif (i-at)%2==0 then
      rect(x+3,y,right-x-6,rh-1,stripe)
    end
    if indent>0 then rect(x+7+indent,y,1,rh,line) end
    local bx=x+10+indent
    if row.dir then
      local c=dark and YELLOW or C(134,76,39)
      for j=0,4 do
        if row.open then rect(bx+j,cy-2+j,9-2*j,1,c) else rect(bx+2+j,cy-4+j,1,9-2*j,c) end
      end
      folderIcon(bx+15,cy-3,dark)
      if row.library then
        local state=row.disabled and "DISABLED" or row.offline and "EMPTY / OFFLINE" or "BROWSE"
        local tw=min(245,(w-200)//2)
        sampleName(self,row.name,bx+39,y,tw,rh,sz,c,true,hot and tip)
        label(self,row.path,bx+tw+50,y,right-bx-tw-242,rh,14,soft())
        label(self,state,right-185,y,130,rh,14,row.offline and CORAL or soft(),1,true)
        local menu="RENAME / "..(row.disabled and "ENABLE" or "DISABLE").." / REFRESH / REMOVE"
        if flat(self,right-46,y+1,40,rh-3,"...",menu,"ghost",false,false,18) or hot and self.right then
          self:libraryPick(row,true);return
        end
        if hot and self.left then self:libraryPick(row);return end
      else
        -- The disclosure arrow and icon already identify a closed folder.
        -- Keep live counts and the reading indicator at every width.
        local status=row.reading and "..." or row.open and tostring(#row.children)
          or not (fit.sideTabs and w<540 and portraitSamples(self)) and "FOLDER"
        local nameW=right-bx-(status and 126 or 51)
        sampleName(self,row.name,bx+39,y,nameW,rh,sz,c,true,hot and tip)
        if status then label(self,status,right-89,y,75,rh,14,c,1,true,fit.sideTabs and "readout" or nil) end
        if hot and self.right then self:fileFolder(row.path);return end
        if hot and self.left then self:toggleFolder(row,i);return end
      end
    else
      if sampleStar(self,row,bx,y,rh,soft()) then return end
      local c=active and (dark and PINK_L or C(135,39,82)) or primary()
      local audio=playing and (self:previewStatus(row.path) and focus.amber() or focus.signal()) or soft()
      if playing then
        for j=0,4 do rect(bx+24+j*2,cy-5+j,2,11-j*2,audio) end
      else
        for j,v in ipairs({4,8,12,6,4}) do rect(bx+22+j*2,cy-v//2,1,v,audio,.68) end
      end
      local cut=right-infoWidth
      if not self.sampleWrap then
        if not self.fileCategory then
          label(self,row.category or "OTHER",cut,y,70,rh,14,active and c or audio,.5,true,"lcd")
        end
        label(self,row.kind or row.type,right-80,y,67,rh,14,soft(),1,true,"lcd")
      end
      if metaX then
        local meta=self:metaFor(row.path,row)
        local manual=meta.manual and (meta.manual.bpm or meta.manual.key or meta.manual.bars)
        local metaColor=manual and accent() or self:metaFilterActive() and audio or soft()
        local tag=self:metaTagText(row.path,row)
        if not tag:match("^[%?%s]+$") or overMeta then
          label(self,tag,metaX,y,metaW,rh,12,metaColor,.5,manual and true or nil)
        elseif self.sampleWrap and (not self.fileCategory or self.fileCategory~=row.category) then
          label(self,row.category or row.type,metaX,y,metaW,rh,14,audio,.5,true,"lcd")
        end
        cut=metaX-4
      end
      if self.libraryHome and row.root then
        local source=self:libraryFor(row.root)
        local col=min(151,w//5)
        label(self,source and source.name or row.root,cut-col,y,col-10,rh,14,soft(),0,true)
        cut=cut-col
      elseif self.fileDeep and row.rel and row.rel~="" then
        local col=min(metaX and 110 or 360,floor(w*.25))
        label(self,row.rel:gsub("[/\\]$",""):gsub("[/\\]"," / "),cut-col,y,col-12,rh,sz-2,soft())
        cut=cut-col
      end
      sampleName(self,row.name,bx+39,y,cut-bx-48,rh,sz,c,active,hot and tip)
      if overMeta and (self.left or self.right) and self:same() then
        if self.right then self:metaTagMenu(row) else self:editSampleMeta(row) end
        return
      end
      if hot and self.right and self.fileDeep then self:revealSample(row);return end
      if hot and self.left and self:same() then self:beginDrop("SAMPLE",nil,row,row.name) end
    end
  end
end
end)()
