local R=work.fxRack
local fmt=string.format
function R.draw(s,now)
  local self=work
  if not R.valid(s) then return R.close(s) end
  if not s.drag and (not s.version or now>=s.nextCheck and r.GetProjectStateChangeCount(0)~=s.version) then
    local ok,err=pcall(function() R.read(s);R.verify(s);R.load(s) end)
    if not ok then R.note(s,"Check rack / "..tostring(err));return R.close(s) end
    if not s.nodes[s.lid] or s.nodes[s.lid].parent~=s.nodes[s.rid] then R.enter(s,s.root)
    elseif s.sel and (not s.nodes[s.sel] or s.nodes[s.sel].parent~=s.nodes[s.lid]) then R.focus(s,s.lid) end
  end
  R.listen(s)
  if s.input then self:input(table.unpack(s.input));s.input=nil
  else self:input(-100,-100,false,false,false,false,0) end
  local root,rack,lane,sel=s.nodes[s.root],s.nodes[s.rid],s.nodes[s.lid],s.nodes[s.sel]
  local mixer=lane.trim~=nil
  local parallel=#rack.kids>1
  local map,macro=s.mode=="map",s.mode=="macro"
  local left,rc,mx,my=self.left,self.right,self.x,self.y
  if s.monitor and (left or rc) then
    -- Restore before any other action can read or persist preview levels.
    R.unlisten(s)
    s.justReleased=true
  else s.justReleased=nil end
  local wheel=self.wheel~=0 and (self.wheel<0 and 1 or -1) or 0
  local action,drop,wheelUsed
  local function hit(...) return self:hit(...) end
  local function later(fn) action=fn end
  local W,H=fit.rackW,fit.rackH
  local D=night.on
  local ink,dim,rose=focus.primary(),focus.soft(),focus.accent()
  local edge=D and night.edge or BORDER_LAV
  local card=D and C(30,36,57) or CREAM_L
  local rail=D and C(36,44,68) or CREAM
  local active=D and C(64,48,75) or C(255,226,235)
  local gold=D and C(235,201,144) or C(154,96,19)
  local aqua=D and MINT or C(30,125,122)
  local lilac=D and PERI or INDIGO
  local lcd=D and C(21,27,46) or C(55,50,94)
  local lamp={aqua,gold,rose,lilac}
  self.rackText={};self.rackFontSize=18
  local function txt(s,x,y,w,h,size,c,align,bold)
    focus.label(self,s,x,y,w,h,size,c or ink,align,bold)
  end
  local function key(s,x,y,w,h,style,off)
    if s=="+ FX" or s=="+ RACK" or s=="OPEN FX" or s=="ENTER RACK" then
      return focus.button(self,x,y,w,h,s,"",s=="+ FX" and "mint" or "normal",off,15)
    end
    local tab=s=="MIX" or s=="MAP" or s=="MACRO"
    local on=style=="mint" or style=="rose" or style=="gold"
    local role=tab and "tab" or style=="gold" and "warn" or (on or s=="OFF" or s=="SOLO" or s=="LISTEN") and "switch" or "ghost"
    return focus.flat(self,x,y,w,h,s,"",role,on,off,h>=24 and 14 or 13)
  end
  local function panel(x,y,w,h,c,b)
    if c==card then focus.pane(x,y,w,h,true);return end
    rect(x+2,y+2,w-2,h,b,.45)
    rect(x+2,y,w-4,h,b);rect(x,y+2,w,h-4,b)
    rect(x+2,y+1,w-4,h-2,c);rect(x+1,y+2,w-2,h-4,c)
  end
  local function icon(x,y,c)
    rect(x,y+6,4,4,c);rect(x+3,y+7,14,2,c)
    rect(x+6,y+1,2,14,c)
    for i=0,2 do
      rect(x+7,y+i*6+1,8,2,c)
      rect(x+13,y+i*6,5,4,({rose,aqua,gold})[i+1])
    end
  end
  local function arrow(x,y,c)
    for i=0,4 do rect(x+i,y-4+i,2,2,c);rect(x+i,y+4-i,2,2,c) end
  end
  local function grip(x,y,c)
    for j=0,2 do for k=0,1 do rect(x+k*4,y+j*4,2,2,c,.73) end end
  end
  -- Keep exactly the same navigation strip as the parent FX chain. The
  -- picker uses this strip for its search field, leaving room for results.
  local Y=296
  local B=(s.pick and H or max(fit.editorMin,H))+252
  local body=s.pick and Y+5 or Y+47
  local navX=self.singlePage and focus.toolLeft()-(fit.sideTabs and 95 or 0) or 10
  local L=10
  local X=min(map and 257 or 333,floor(W*(map and .21 or .25)))
  local Z=W-clamp(floor(W*.23),227,315)
  local right=W-10;local cW=Z-X-8
  local Cw=right-Z
  local soft=mix(rail,edge,.38)
  local muted=mix(edge,dim,.43)
  local deep=D and C(22,27,46) or C(247,243,251)
  local focusbg=D and C(48,39,66) or C(255,238,243)
  local function wire(x1,y1,x2,y2,c,a)
    rect(min(x1,x2),min(y1,y2),abs(x1-x2)+1,abs(y1-y2)+1,c,a)
  end
  local function pad(x,y,w,h,c)
    rect(x+2,y,w-4,h,c);rect(x,y+2,w,h-4,c)
  end
  local function chip(s,x,y,w,c,sel)
    pad(x,y,w,19,sel and c or mix(card,c,.16))
    txt(s,x,y-1,w,20,12,sel and card or c,.5,true)
  end
  local function sep(x,y,len)
    rect(x,y,len,1,edge,.64)
  end
  local function led(x,y,c)
    rect(x-2,y-2,5,5,c);rect(x-1,y-1,3,3,rail,.27)
  end
  local function caption(s,x,y,w,col)
    rect(x,y+11,3,13,col)
    txt(s,x+10,y,w-10,34,0,ink)
  end
  local function field(s,x,y,w,active)
    panel(x,y,w,26,deep,active and rose or edge)
    frame(x+10,y+7,8,8,dim,1,2)
    for i=0,4 do rect(x+17+i,y+14+i,2,2,dim) end
    txt(s,x+29,y-1,w-(fit.sideTabs and not active and 34 or 59),27,15,active and ink or dim)
    if active then txt("X",x+w-25,y,23,26,0,dim) end
  end
  local function slider(x,y,w,v,c,p,zero)
    rect(x,y-2,w,4,p or soft)
    rect(x,y-2,w*v,4,c,.86)
    if zero then rect(x+w*zero,y-5,1,10,dim,.8) end
    rect(x+w*v-3,y-6,7,12,c)
    rect(x+w*v-2,y-1,5,1,card)
  end
  local function front(x,w)
    panel(x,body,w,B-body,card,edge)
    rect(x+2,body+1,w-4,34,rail,.55)
    sep(x+1,body+35,w-2)
  end
  local function window(id,count,rows,x,y,w,h,seek)
    local limit=max(0,count-rows)
    local off=s.scroll[id] or 0
    if seek then off=seek-1-floor(rows/2) end
    if wheel~=0 and hit(x,y,w,h) and not self.shift then
      local nextOff=clamp(off+wheel*max(1,rows//5),0,limit)
      if nextOff~=off then off,wheelUsed=nextOff,true end
    end
    if limit>0 then
      local bar=max(12,floor(h*rows/count))
      if left and hit(x+w-9,y,9,h) then s.drag={bar=id} end
      if s.drag and s.drag.bar==id then off=floor((my-y-bar/2)*limit/(h-bar)+.5) end
      rect(x+w-7,y,5,h,soft)
      rect(x+w-7,y+floor((h-bar)*clamp(off,0,limit)/limit),5,bar,lilac)
    end
    off=clamp(off,0,limit);s.scroll[id]=off
    return off+1,min(count,off+rows)
  end
  local function control(x,y,w,c,b,m,zero)
    local v=m and s.macros[m].val or (b and R.getValue(s,b))
    slider(x,y,w,v or 0,c,soft,zero)
    if v and hit(x-3,y-9,w+6,19) then
      if left then s.drag={bind=b,macro=m,label=m and s.macros[m].name or b.name,x=x,w=w}
      elseif rc and b then
        if zero then s.drag={bind=b,label=b.name};R.apply(s,s.drag,zero);R.endDrag(s)
        else later(function() R.editParam(s,b) end) end
      end
    end
  end
  local function nameNode(n)
    local value=self:ask("RENAME","Name",n.name)
    if value then R.change(s,"Rename",function() R.rename(s,R.at(s,n.id),value) end) end
  end
  local function addLane(dry)
    local id
    if R.change(s,"Add chain",function()
      id=R.lane(s,rack.id,dry and "Dry" or "Chain "..(#rack.kids+1),true)
    end) then R.focus(s,id);R.note(s,mixer and "New chain muted / M to enable" or "New branch at 0% / raise LEVEL") end
  end
  local function addMixer()
    if r.MB("在本组每条链末尾添加 MARINE Rack Output JSFX，提供增益、平衡、静音、独奏和宏源。\n"..
      "并联 0% 改为 JSFX 静音，其他电平保持原值。换机需带上 RackOutput_v1.jsfx。继续吗？\n\n"..
      "Add Rack Output JSFX to each chain? Parallel 0% branches become muted. "..
      "Keep the JSFX with your project when moving to another machine.","MARINE / MIX+",4)==6 then
      R.enableMixer(s,rack.id)
    end
  end
  local function menu(n)
    local branch=n.kind=="chain"
    local group=n.kind=="rack"
    local items={"重命名 / Rename","打开原生界面 / Open native","删除 / Delete"}
    if branch then
      items[4]="插入预设子组 / Insert rack preset"
      items[5]="链用途 / Chain role"
    elseif group then
      items[4]="解散单链组 / Ungroup single chain"
      items[5]="打开子组 / Enter rack"
      items[6]="结构说明与音色备注 / Rack notes"
    elseif not branch then
      items[4]="复制 / Duplicate"
      items[5]="编组至选中位置 / Group range to selection"
    end
    local k=self:menu(items)
    if k==1 then nameNode(n)
    elseif k==2 then R.editor(s,n)
    elseif k==3 then
      if branch and #n.parent.kids<2 then return R.note(s,"Keep one chain") end
      local warn=branch and #n.parent.kids==2 and "\nLast chain becomes serial. Wet will blend in dry signal below 100%." or ""
      if r.MB("Delete "..n.name.." and its contents?"..warn,"MARINE",4)==6 and
        R.change(s,"Delete",function()
          R.remove(s,n.id)
          if branch then R.gates(s,n.parent.id) end
          if n.id==s.root then s.root=nil end
        end) then
        if not s.root then R.close(s) elseif branch then R.enter(s,s.rid) else R.focus(s,lane.id) end
      end
    elseif k==4 and branch then R.presets(s,n.id)
    elseif k==4 and group then
      if r.MB("Ungroup and remove Container Wet and any Rack Output stage?","MARINE",4)==6 and
        R.change(s,"Ungroup",function() R.dissolve(s,n.id) end) then
        if s.root then R.focus(s,n.parent.id) else R.close(s) end
      end
    elseif k==4 then
      local id
      if R.change(s,"Duplicate",function() id=R.move(s,n.id,n.parent.id,n.pos+1,true) end) then R.focus(s,id) end
    elseif k==6 and group or k==5 and branch then R.annotate(s,n)
    elseif k==5 and group then R.enter(s,n.id)
    elseif k==5 then
      local ids,id={},nil
      local p=sel and sel.parent==n.parent and sel.pos or n.pos
      for i=min(p,n.pos),max(p,n.pos) do ids[#ids+1]=n.parent.kids[i].id end
      if R.change(s,"Group range",function() id=R.group(s,n.parent.id,ids,"Layer") end) then R.focus(s,id) end
    end
  end
  local function choose(n,dbl)
    if rc then later(function() menu(n) end)
    elseif left then
      later(function()
        if dbl and s.last==n.id and now-s.time<.36 then
          if n.kind=="rack" then R.enter(s,n.id) else R.editor(s,n) end
          s.last=nil
        else s.last=n.id;s.time=now;R.focus(s,n.id) end
      end)
    end
  end
  local function search(x,y,w,owner,title,jump)
    local function apply(q)
      owner.query=q;s.scroll.pick=0
      if jump and q~="" then jump(0) end
    end
    local editing=self:searchEditing("rack")
    field(self:searchDisplay("rack",owner.query,title),x,y,w,editing or owner.query~="")
    if left and hit(x,y,w,26) then
      if mx>x+w-26 and owner.query~="" then apply("")
      else self:searchStart("rack",owner.query,{apply=apply,commit=function() if jump then jump(0) end end}) end
    end
  end
  local function pick(params)
    local p={params=params,query="",list={},next=0,id=sel and sel.id,insertPos=sel and sel.parent==lane and sel.pos+1 or R.size(lane)+1,favOnly=false,favKey=""}
    if params then p.count=r.TrackFX_GetNumParams(s.tr,sel.idx)
    else p.list=self:loadFXCatalog(false) or {} end
    s.pick=p;s.scroll.pick=0;s.learn=nil
    self:searchStart("rack","",{apply=function(q) p.query=q;s.scroll.pick=0 end})
  end
  local function browser(p)
    if p.params then
      if not sel or not R.live(s,sel) or sel.id~=p.id then return R.back(s) end
      for j=p.next,min(p.next+95,p.count-1) do
        local _,name=r.TrackFX_GetParamName(s.tr,sel.idx,j,"")
        if name and name~="" and name~="MIDI" then p.list[#p.list+1]={label=name,k=j} end
        p.next=j+1
      end
    end
    panel(10,Y+1,W-20,B-Y,card,edge)
    local fieldX=navX+219
    caption(p.params and "PARAMETERS" or "ADD FX",navX+103,260,113,aqua)
    search(fieldX,265,W-fieldX-91,p,"Filter by name...")
    local stars={}
    for _,name in ipairs(self.fxStars or {}) do stars[name]=true end
    if not p.params and key(p.favOnly and "ALL" or "FAV",W-79,265,59,25,p.favOnly and "normal" or "gold") then
      p.favOnly=not p.favOnly;p.favKey="";p.filtered=nil
    end
    if p.q~=p.query or p.loaded~=#p.list then
      p.q,p.loaded,p.filtered=p.query,#p.list,{}
      for _,it in ipairs(p.list) do
        if it.label:lower():find(p.q:lower(),1,true) and (not p.favOnly or stars[it.label]) then p.filtered[#p.filtered+1]=it end
      end
    end
    local n=#p.filtered
    local room=B-body-(H>=116 and 33 or 0)
    local i,j=window("pick",n,room//30,15,body,W-30,room)
    for a=i,j do
      local it=p.filtered[a]
      local y=body+(a-i)*30
      local hot=hit(16,y,W-44,30)
      rect(16,y,W-44,29,hot and active or a%2==0 and rail or deep)
      txt(tostring(it.k and it.k+1 or a),27,y,65,29,14,lilac)
      txt((stars[it.label] and '★ ' or '')..it.label,100,y,W-230,29,17,ink)
      chip(p.params and "PIN" or "+ ADD",W-112,y+5,70,aqua,hot)
      if hot and rc and not p.params then
        self:fxStar(it.label);p.loaded=nil;p.favKey='';return
      end
      if hot and left then later(function()
        if p.params then
          local b=R.binding(s,sel,it.k)
          if not b then return R.note(s,"No stable parameter ID") end
          R.pin(s,b)
        else
          local id
          if not R.change(s,"Add FX",function()
            id=R.insert(s,lane.id,clamp(p.insertPos,1,R.size(R.at(s,lane.id))+1),it.label).id
            p.insertPos=R.at(s,id).pos+1
          end) then return end
          R.focus(s,id)
        end
        s.pick=nil;self:searchStop()
      end) end
    end
    if H>=116 then
      local dest=p.params and sel.name or lane.path..(sel and "  /  INSERT AFTER  "..sel.name or "  /  INSERT AT END")
      txt(fmt("%d  matches     /     %s",n,dest),25,B-32,W-50,29,14,dim)
    end
  end
  local function header()
    local y=Y+7
    panel(10,Y+1,W-20,39,rail,edge)
    local a=W>=1130 and 300 or 179
    local nx=22
    txt(root.name,nx,y,a-nx-7,25,17,ink,0,true)
    if left and hit(nx,y,a-nx-7,25) then later(function() nameNode(root) end) end
    for i,mode in ipairs({"mix","map","macro"}) do
      if key(mode:upper(),a+(i-1)*62,y,58,25,s.mode==mode and "rose" or "light")==1 then
        later(function() s.mode=mode;s.reveal=true;s.learn=nil end)
      end
    end
    local hits,pos={},nil
    local function matches()
      hits={};pos=nil
      local query=s.query:lower()
      for _,n in ipairs(s.order) do
        local role=s.roles[n.id]
        if n~=root and R.inside(n,root) and n.kind~="trim" and
            (n.name:lower():find(query,1,true) or role and role:lower():find(query,1,true)) then
          hits[#hits+1]=n
          if n.id==s.match then pos=#hits end
        end
      end
    end
    local function jump(dir)
      matches()
      if #hits==0 then s.match=nil;return end
      local n=hits[dir==0 and 1 or ((pos or 0)+dir-1)%#hits+1]
      s.match=n.id
      R.focus(s,n.id);s.mode="map"
    end
    if s.query~="" then matches() end
    local b=W-311
    search(a+194,y,b-a-325,s,b-a<512 and "Find..." or "Find FX / chains...",jump)
    txt(s.query=="" and "" or (pos or 0).."/"..#hits,b-130,y,52,25,13,dim,.5,true)
    if key("<",b-75,y,28,25,nil,#hits==0)==1 then jump(-1) end
    if key(">",b-43,y,28,25,nil,#hits==0)==1 then jump(1) end
    local on=r.TrackFX_GetEnabled(s.tr,root.idx)
    if key(on and "RACK ON" or "BYPASS",b,y,84,25,on and "mint" or "gold")==1 then R.bypass(s,root) end
    local preset=key("PRESETS",b+90,y,91,25,"normal")
    if preset then later(function() R.presets(s,preset==2 and lane.id or nil) end) end
    if key("SAVE",b+187,y,61,25)==1 then later(function() R.save(s) end) end
    if key("...",b+254,y,38,25)==1 then later(function() menu(root) end) end
  end
  local function beginDrag(n)
    s.drag={id=n.id,label=n.name,fromX=mx,fromY=my,copy=s.copy,version=r.GetProjectStateChangeCount(0)}
  end
  local function inspector()
    front(Z,Cw)
    local x,w,y=Z+12,Cw-24,body+41
    caption("INSPECT",x,body,w-90,aqua)
    if key("OPEN FX",right-102,body+5,94,24,"normal",not sel)==1 then R.editor(s,sel) end
    if not sel then
      txt("Direct signal",x,y,w,32,18,gold,0,true)
      txt("Empty chain  /  stereo",x,y+36,w,25,15,dim)
      if key("+ FX",x,y+72,w,26,"rose")==1 then later(function() pick(false) end) end
      return
    end
    local group=sel.kind=="rack"
    local on=r.TrackFX_GetEnabled(s.tr,sel.idx)
    txt(sel.name,x,y,w-62,30,18,ink,0,true)
    if key(on and "ON" or "OFF",right-66,y+2,54,24,on and "mint" or "gold")==1 then R.bypass(s,sel) end
    txt(group and #sel.kids.." parallel chains" or sel.title,x,y+28,w,20,13,dim)
    local list=s.pins[sel.id] or {}
    if group then
      list={}
      for _,n in ipairs(s.order) do
        if R.inside(n,sel) then for _,b in ipairs(s.pins[n.id] or {}) do list[#list+1]=b end end
      end
    end
    local top=y+57
    local slots=clamp((B-top-56)//42,1,group and 4 or 3)
    local ht=min(58,(B-top-56)//slots)
    local iy=top+slots*ht
    panel(x-2,top-3,w+4,slots*ht+3,deep,edge)
    local lo,hi=window("pins"..sel.id,#list,slots,x,top,w,slots*ht)
    if #list==0 then
      txt(group and "Learn controls inside" or "No pinned parameters",x+4,top+5,w-8,slots*ht-10,15,dim,.5)
    end
    for i=lo,hi do
      local b=list[i];local cy=top+(i-lo)*ht
      local c=lamp[(i-lo)%4+1]
      local v,str=R.getValue(s,b)
      txt(b.name,x+8,cy+1,w-86,ht-19,14,ink)
      txt(str,x+w-76,cy+1,59,ht-19,14,c,1,true)
      control(x+10,cy+ht-13,w-29,c,b)
      if (rc or left) and hit(x+4,cy,w-15,ht-23) then later(function() R.editParam(s,b) end) end
    end
    if group then
      if key("ENTER RACK",x,iy+9,w-44,24,"normal")==1 then later(function() R.enter(s,sel.id) end) end
    else
      local p=floor((w-47)/2)
      if key(s.learn and "ARMED" or "LEARN",x,iy+9,p,24,s.learn and "rose" or "mint")==1 then
        R.arm(s);if s.learn then R.editor(s,sel) end
      end
      if key("PARAMS",x+p+4,iy+9,p,24)==1 then later(function() pick(true) end) end
    end
    if key("...",x+w-39,iy+9,39,24)==1 then later(function() menu(sel) end) end
    if B-iy>=112 then
      sep(x,iy+46,w);caption("SIGNAL PATH",x,iy+50,114,gold)
      txt(sel.path,x,iy+81,w,23,14,dim)
    end
    if B-iy>=153 then
      sep(x,iy+116,w)
      txt("Right-click a pin to map a macro",x,iy+120,w,26,14,dim)
    end
  end
  local function strip(l,x,y,w)
    local count=R.size(l)
    if count<1 then return end
    local visible=min(count,max(1,w//21))
    local off=clamp((sel and sel.parent==l and sel.pos or 1)-1-visible//2,0,count-visible)
    if hit(x,y,w,24) and wheel~=0 and sel and sel.parent==l then
      local n=l.kids[clamp(sel.pos+wheel,1,count)]
      if n~=sel then
        wheelUsed=true
        later(function() R.focus(s,n.id) end)
      end
    end
    for i=1,visible do
      local n=l.kids[i+off]
      local cx=x+floor((i-1)*w/visible)
      local cw=floor(w/visible)-2
      local hot=hit(cx,y,cw,23)
      local a=sel==n
      rect(cx,y,cw,22,a and active or hot and soft or rail)
      rect(cx,y+21,cw,2,a and rose or n.kind=="rack" and gold or muted)
      if a then frame(cx,y,cw,22,rose,1,1) end
      txt(tostring(n.pos),cx,y,cw,22,13,a and rose or dim,.5,a)
      if hot then choose(n,true) end
    end
  end
  local function mixView()
    local w=X-L-8
    front(L,w)
    if w>=299 then caption(parallel and "PARALLEL" or "SERIAL",L+9,body,78,rose) end
    if key("+ SET",X-216,body+5,56,24,"normal")==1 then
      local k=self:menu({"低频保护 / Low protect 120 Hz  ·  JS 3-Band Splitter",
        "并联失真 / Parallel drive 75:25  ·  JS Saturation","Dry + Wet 50:50",
        "Mid + Side  ·  JS Stereo Field","空链 / Sub + Punch + Air","空链 / Dry + Punch + Space + Air","Cancel"})
      if k and k>0 and k<7 then later(function()
        if k<=4 then R.recipe(s,k) else R.structure(s,k-3) end
      end) end
    end
    if key("+ CHAIN",X-156,body+5,81,24,"normal")==1 then later(function() addLane(false) end) end
    if key("+ DRY",X-71,body+5,55,24)==1 then later(function() addLane(true) end) end
    local y=body+41
    local room=B-y-29
    local rows=max(1,room//69)
    local h=min(82,room//rows)
    local first,last=window("lanes",#rack.kids,rows,L+2,y,w-4,room)
    local colw=w-23
    for i=first,last do
      local l=rack.kids[i]
      local x,cy=L+10,y+(i-first)*h
      local c=lamp[(i-1)%4+1]
      local hot=hit(x,cy,colw,h-5)
      local chosen=l==lane
      local target=hot and s.drag and s.drag.id
      local wet,k=R.wet(s,l)
      if not wet then s.version=nil;return end
      local enabled=r.TrackFX_GetEnabled(s.tr,l.idx)
      panel(x,cy,colw,h-5,chosen and active or hot and soft or rail,target and aqua or chosen and rose or edge)
      rect(x,cy+3,3,h-11,c)
      txt(fmt("%02d",i),x+10,cy+4,25,27,14,c,0,true)
      local extra=mixer and (wet<1 or not enabled) and 51 or 0
      txt(l.name,x+34,cy+4,colw-107-extra,27,16,enabled and ink or dim,0,true)
      if hot and (rc or left and mx<x+colw-72-extra and my<cy+34) then choose(l) end
      if extra>0 and key(enabled and fmt("%.0f%%",100*wet) or "BYP",x+colw-120,cy+6,47,22,"gold")==1 then
        R.editor(s,l)
      end
      local sy=cy+h-25
      if mixer then
        local gain=r.TrackFX_GetParam(s.tr,l.trim.idx,0)
        local pan=r.TrackFX_GetParam(s.tr,l.trim.idx,1)
        local mute=r.TrackFX_GetParam(s.tr,l.trim.idx,2)>.5
        local solo=r.TrackFX_GetParam(s.tr,l.trim.idx,3)>.5
        if key("M",x+colw-69,cy+6,28,22,mute and "rose" or nil)==1 then later(function() R.switch(s,l,2) end) end
        if key("S",x+colw-36,cy+6,28,22,solo and "gold" or nil)==1 then later(function() R.switch(s,l,3) end) end
        local sw=floor((colw-102)*.65)
        control(x+13,sy,sw,c,R.binding(s,l.trim,0),nil,60/72)
        txt(fmt("%.1f",gain),x+sw+17,sy-10,42,20,13,dim,.5)
        control(x+sw+64,sy,colw-sw-103,lilac,R.binding(s,l.trim,1),nil,.5)
        txt(pan==0 and "C" or (pan<0 and "L" or "R")..floor(abs(pan)),x+colw-37,sy-10,33,20,12,dim,.5,true)
      else
        if key(enabled and "ON" or "BYP",x+colw-60,cy+6,51,22,not enabled and "gold" or wet>0 and "mint" or "normal")==1 then R.bypass(s,l) end
        txt(parallel and "LEVEL" or "WET",x+10,sy-11,43,22,12,dim,0,true)
        control(x+57,sy,colw-111,c,R.binding(s,l,k),nil,parallel and 0 or 1)
        txt(fmt("%.0f%%",100*wet),x+colw-49,sy-11,41,22,14,wet>0 and ink or gold,1,true)
      end
      if target then drop={pid=l.id,pos=R.size(l)+1} end
    end
    if key("NATIVE",L+7,B-27,80,22,"normal")==1 then R.editor(s,rack) end
    txt(fmt("%d FX",R.size(lane)),L+87,B-28,w-157,24,13,dim,.5)
    if key(mixer and "JSFX" or "MIX+",L+w-70,B-27,62,22,mixer and "gold" or "normal")==1 then
      if mixer then R.editor(s,lane.trim) else later(addMixer) end
    end
    front(X,cW)
    txt(rack.name.."  /  "..lane.name,X+12,body,cW-179,35,16,ink,0,true)
    if key("+ FX",Z-170,body+5,55,24,"rose")==1 then later(function() pick(false) end) end
    if key("+ RACK",Z-111,body+5,62,24,"normal")==1 then later(function()
      local id
      if R.change(s,"New layer",function() id=R.group(s,lane.id,{},"Layer") end) then R.enter(s,id) end
    end) end
    if key("...",Z-45,body+5,31,24)==1 then later(function() menu(lane) end) end
    local x,cw=X+8,cW-21
    local bank=s.ab and s.ab[lane.id] or {}
    for i,slot in ipairs({"A","B"}) do
      local bx=x+(i-1)*40
      local b=key(bank[slot] and slot or slot.."+",bx,y,36,23,bank[slot] and "normal" or nil)
      if b then later(function() R.compare(s,lane.id,slot,b==2) end) end
      hit(bx,y,36,23,bank[slot] and "RECALL "..slot.." / RIGHT: REPLACE" or "CAPTURE "..slot)
    end
    local audition=s.monitor
    local solo=key("SOLO",x+82,y,55,23,audition and not audition.hold and "gold" or nil,not parallel)
    local ear=key("LISTEN",x+141,y,72,23,audition and audition.hold and "mint" or nil,not parallel)
    hit(x+141,y,72,23,"HOLD TO HEAR THIS CHAIN")
    if ear==1 or solo==1 and not s.justReleased then
      later(function() R.monitor(s,lane.id,ear==1,GFX.getchar(65537)&3) end)
    end
    local role=s.roles[lane.id]
    if key("ROLE",x+220,y,51,23,role and "normal" or nil)==1 then later(function() R.annotate(s,lane) end) end
    txt(role or (cw>612 and "Add a chain role" or ""),x+278,y,cw-353,23,14,role and gold or dim,0,true)
    if key("NOTES",x+cw-69,y,69,23,s.notes[root.id] and "normal" or nil)==1 then later(function() R.annotate(s,root) end) end
    y=y+30
    local n=R.size(lane)
    local nr=max(1,(B-y-40)//35)
    local rh=min(43,(B-y-40)//nr)
    local lo,hi=window("mix",n,nr,X+2,y,cW-4,B-y-40)
    local dy
    for i=lo,hi do
      local f=lane.kids[i]
      local cy=y+(i-lo)*rh
      local hot=hit(x,cy,cw,rh)
      local on=r.TrackFX_GetEnabled(s.tr,f.idx)
      local group=f.kind=="rack"
      local c=group and gold or sel==f and rose or dim
      rect(x,cy,cw,rh-2,f==sel and active or hot and soft or i%2==0 and deep or rail)
      rect(x,cy+3,2,rh-8,c)
      grip(x+9,cy+rh//2-6,c)
      txt(fmt("%02d",i),x+23,cy,26,rh-2,14,c,0,true)
      txt(f.name,x+51,cy,cw-218,rh-2,16,on and ink or dim,0,sel==f)
      if group then icon(x+cw-165,cy+rh//2-8,c) end
      local ky=cy+(rh-24)//2
      if key(on and "ON" or "OFF",x+cw-141,ky,42,22,on and "mint" or "gold")==1 then R.bypass(s,f) end
      if key(group and "ENTER" or "OPEN",x+cw-94,ky,55,22,"normal")==1 then later(function()
        if group then R.enter(s,f.id) else R.focus(s,f.id);R.editor(s,f) end
      end) end
      if key("...",x+cw-34,ky,30,22)==1 then later(function() menu(f) end) end
      if hot and mx<x+cw-143 then
        if left and mx<x+22 then beginDrag(f) else choose(f,true) end
      end
      if hot and s.drag and s.drag.id then
        local below=my>=cy+rh/2
        dy=cy+(below and rh or 0)
        drop={pid=lane.id,pos=i+(below and 1 or 0)}
      end
    end
    if n==0 then txt("Dry  /  add FX or drag here",x,y,cw,B-y-42,16,dim,.5) end
    if s.drag and s.drag.id and not dy and hit(x,y,cw,B-y-40) then
      dy=y+max(0,hi-lo+1)*rh;drop={pid=lane.id,pos=hi+1}
    end
    if dy then rect(x,dy-1,cw,2,aqua) end
    strip(lane,x,B-33,cw)
  end
  local function mapView()
    local w=X-L-8
    front(L,w)
    caption("OUTLINE",L+11,body,79,rose)
    if key("+ CHAIN",X-98,body+5,80,24,"normal")==1 then later(function() addLane(false) end) end
    local tree={}
    local function walk(p,depth)
      for _,n in ipairs(p.kids) do
        if n.kind=="chain" or n.kind=="rack" then
          local a={n=n,depth=depth}
          tree[#tree+1]=a
          if n==lane then tree.seek=#tree end
          for _,v in ipairs(n.kids) do if v.kind=="rack" or v.kind=="chain" then a.more=true;break end end
          if a.more and not s.collapsed[n.id] then walk(n,depth+1) end
        end
      end
    end
    walk(root,0)
    local top=body+40
    local rows=(B-top-5)//30
    local lo,hi=window("tree",#tree,rows,L+1,top,w-4,B-top-6,s.reveal and tree.seek)
    for i=lo,hi do
      local t=tree[i];local n=t.n
      local y=top+30*(i-lo)
      local x=L+8+min(t.depth*14,w//2)
      local chosen=lane==n or sel==n
      local hot=hit(L+4,y,w-16,30)
      local c=chosen and rose or n.kind=="rack" and gold or ink
      rect(L+4,y,w-16,29,chosen and active or hot and soft or i%2==0 and rail or card)
      if chosen then rect(L+4,y,3,29,rose) end
      if t.more then txt(s.collapsed[n.id] and ">" or "V",x,y,15,30,0,dim)
      else rect(x+4,y+13,5,5,muted) end
      txt(n.name,x+20,y,L+w-x-62,30,15,c,0,n.kind=="rack" or chosen)
      txt(tostring(R.size(n)),L+w-41,y,22,30,13,c,1)
      if hot and left then later(function()
        if t.more and mx<x+18 then s.collapsed[n.id]=not s.collapsed[n.id]
        elseif n.kind=="rack" then R.enter(s,n.id) else R.focus(s,n.id) end
      end) elseif hot and rc then later(function() menu(n) end) end
    end
    front(X,cW)
    local y,rx=body+5,Z-15
    txt(rack.path,X+12,body,cW-293,35,16,ink,0,true)
    if key("+ FX",rx-260,y,50,24,"normal")==1 then later(function() pick(false) end) end
    if key("TRACE",rx-206,y,59,24,s.trace and "mint" or nil)==1 then s.trace=not s.trace end
    if key("-",rx-141,y,26,24)==1 then s.zoom=max(.55,s.zoom-.15);s.reveal=true end
    txt(fmt("%.0f%%",100*s.zoom),rx-113,y,46,24,13,dim,.5)
    if key("+",rx-66,y,26,24)==1 then s.zoom=min(1.75,s.zoom+.15);s.reveal=true end
    if key("FIT",rx-37,y,37,24)==1 then s.zoom=1;s.reveal=true end
    local x0,x1=X+43,X+cW-44
    local full=x1-x0
    local height=B-top-60
    local n=#rack.kids
    local count=clamp(floor(height/(96*s.zoom)),1,n)
    local h=min(182,floor(height/count))
    local start=top+floor((height-count*h)/2)
    rect(X+2,top,cW-4,height,deep)
    for y1=top+7,top+height-1,16 do for x=X+8,rx,16 do rect(x,y1,1,1,dim,.25) end end
    local id="map"..rack.id
    local horiz=id.."slots"
    local page=max(1,floor(full/(155*s.zoom)))
    local longest=1
    for _,l in ipairs(rack.kids) do longest=max(longest,R.size(l)) end
    local xoff=s.scroll[horiz] or 0
    if s.reveal then xoff=sel and max(0,sel.pos-1-page//2) or 0 end
    local over=hit(X+4,top,cW-15,height)
    if over and self.shift then xoff=xoff+wheel end
    local pan=s.drag
    if pan and pan.pan then
      xoff=pan.col+floor((pan.x-mx)*page/full+.5)
      s.scroll[id]=pan.row+floor((pan.y-my)/h+.5)
    end
    if pan and pan.id and over and now>=(pan.nextScroll or 0) then
      if mx<x0 then xoff=xoff-1 elseif mx>x1 then xoff=xoff+1 end
      if my<top+16 then s.scroll[id]=(s.scroll[id] or 0)-1
      elseif my>top+height-16 then s.scroll[id]=(s.scroll[id] or 0)+1 end
      pan.nextScroll=now+.25
    end
    local cap=max(0,longest-page)
    if cap>0 then
      if hit(X+13,B-12,cW-26,11) and left then s.drag={line=true} end
      if s.drag and s.drag.line then xoff=floor((mx-X-13)*longest/(cW-26)-page/2+.5) end
    end
    xoff=clamp(xoff,0,cap);s.scroll[horiz]=xoff
    local first,last=window(id,n,count,X+2,top,cW-4,height,s.reveal and lane.pos)
    s.reveal=nil
    local bus=start+floor(h*.62)
    local center=bus+(last-first)*h//2
    for _,x in ipairs({x0,x1}) do wire(x,bus,x,bus+(last-first)*h,muted,1) end
    txt("IN",X+4,center-24,34,18,0,rose);txt("OUT",x1+4,center-24,36,18,0,rose)
    wire(X+8,center,x0,center,rose,1);wire(x1,center,rx,center,rose,1)
    local block=false
    for i=first,last do
      local l=rack.kids[i]
      local selected=l==lane
      local c=selected and rose or lamp[(i-1)%4+1]
      local trace=s.trace and selected and rose or muted
      local cy=bus+(i-first)*h
      local y0=start+(i-first)*h
      local len=R.size(l)
      local offset=min(xoff,max(0,len-page))
      local visible=min(page,len)
      local nodeW=min(200,floor(full/max(1,visible))-20)
      local nodeH=min(64,max(28,floor(h*.65)-10))
      local wet=R.wet(s,l)
      if not wet then s.version=nil;return end
      local off=not r.TrackFX_GetEnabled(s.tr,l.idx)
      local level=fmt("%s %.0f%%",parallel and "LEVEL" or "WET",100*wet)
      if off then level="BYPASS"
      elseif mixer then
        off=r.TrackFX_GetParam(s.tr,l.trim.idx,2)>.5 or r.TrackFX_GetParam(s.tr,l.trim.idx,4)>.5
        level=off and "MUTE" or (wet<1 and fmt("%.0f%%  ",100*wet) or "")..fmt("%.1f dB",r.TrackFX_GetParam(s.tr,l.trim.idx,0))
      end
      local outW=mixer and 62 or 0
      local role=s.roles[l.id]
      txt(fmt("%02d   %s",i,l.name)..(role and "  /  "..role or ""),x0+16,y0,full-148-outW,23,15,c,0,true)
      txt(level,x1-125-outW,y0,112,23,14,off and rose or dim,1)
      if mixer and key("JSFX",x1-61,y0,57,21,"gold")==1 then
        block=true;R.editor(s,l.trim)
      elseif hit(x0,y0,full-outW,23) then block=true;choose(l) end
      wire(x0,cy,x1,cy,trace,1);led(x0,cy,c);led(x1,cy,c)
      if len==0 then chip("DRY",x0+full//2-29,cy-9,58,gold,false) end
      for j=1,visible do
        local f=l.kids[j+offset]
        local x=x0+floor(full*(j-.5)/visible)-nodeW//2
        local ny=cy-nodeH//2
        local on=r.TrackFX_GetEnabled(s.tr,f.idx)
        local hot=hit(x,ny,nodeW,nodeH)
        local group=f.kind=="rack"
        local line=sel==f and rose or group and lilac or c
        panel(x,ny,nodeW,nodeH,sel==f and active or hot and soft or rail,sel==f and rose or edge)
        rect(x+3,ny,nodeW-6,2,on and line or muted)
        led(x,cy,line);led(x+nodeW,cy,line)
        arrow(x-9,cy,trace)
        grip(x+8,cy-5,line)
        if group and nodeW>132 then icon(x+21,ny+7,lilac) end
        local dx=group and nodeW>132 and 43 or 19
        txt(f.name,x+dx,ny+2,nodeW-dx-27,nodeH>=45 and 30 or nodeH-3,15,on and ink or dim,0,true)
        if nodeH>=45 then
          local b=(s.pins[f.id] or {})[1]
          local str=group and #f.kids.." chains" or b and select(2,R.getValue(s,b)) or "FX  /  "..f.pos
          txt(on and str or "Bypassed",x+9,ny+nodeH-24,nodeW-17,21,13,dim)
        end
        if group then arrow(x+nodeW-17,ny+15,lilac)
        else
          frame(x+nodeW-21,ny+9,11,11,dim,1,1)
          rect(x+nodeW-15,ny+7,7,6,rail)
          for k=0,6 do rect(x+nodeW-16+k,ny+13-k,2,2,line) end
          rect(x+nodeW-14,ny+7,6,1,line);rect(x+nodeW-9,ny+7,1,6,line)
        end
        if hot then
          block=true
          if left and mx<x+20 then beginDrag(f)
          elseif left and mx>x+nodeW-27 then later(function()
            if group then R.enter(s,f.id) else R.focus(s,f.id);R.editor(s,f) end
          end) else choose(f,true) end
        end
      end
      if s.drag and s.drag.id and hit(x0,y0+22,full,h-22) then
        local slot=clamp(floor((mx-x0)*visible/full+.5),0,visible)
        local at=visible==0 and x0+full//2 or x0+floor(full*slot/visible)
        local moved=s.nodes[s.drag.id]
        if moved and not R.inside(l,moved) then
          drop={pid=l.id,pos=offset+slot+1}
          local y=cy-nodeH//2-2
          rect(at-1,y,3,nodeH+4,aqua)
          rect(at-5,y,11,3,aqua);rect(at-5,y+nodeH+1,11,3,aqua)
        end
      end
    end
    if over and left and not block and not s.drag then s.drag={pan=true,col=xoff,row=first-1,x=mx,y=my} end
    sep(X+1,B-60,cW-2)
    txt(lane.name.."   /   "..(sel and sel.pos or 0).." of "..R.size(lane),X+14,B-59,cW-194,24,15,ink,0,true)
    txt(parallel and #rack.kids.." parallel chains" or "Serial chain",rx-175,B-59,170,24,14,gold,1,true)
    strip(lane,X+12,B-35,cW-24)
    if cap>0 then
      rect(X+13,B-8,cW-26,3,soft)
      rect(X+13+xoff*(cW-26)/longest,B-9,page*(cW-26)/longest,5,lilac)
    end
  end
  local function macros()
    local w=X-L-8
    local activeMacro=s.macros[s.macro]
    local contextTarget=s.macroTarget and activeMacro.targets[s.macroTarget]
    local contextNode=contextTarget and s.nodes[contextTarget.id] or sel
    local contextPath=contextNode and contextNode.path or (lane and lane.path or "No target selected")
    local function contextBar(x,y,w)
      panel(x+4,y,w-8,30,deep,edge)
      rect(x+8,y+4,3,21,rose)
      txt("ROUTE CONTEXT",x+18,y+1,112,27,13,rose,0,true)
      txt(contextPath.."  •  "..#activeMacro.targets.." target"..(#activeMacro.targets==1 and "" or "s"),x+137,y+1,w-252,27,14,ink,0,true)
      local bx=x+w-111
      if key("MAP",bx,y+4,52,22,"normal")==1 then
        later(function()
          if contextNode then R.focus(s,contextNode.id) end
          s.mode="map";s.reveal=true
        end)
      end
      if key("MIX",bx+55,y+4,50,22,"normal")==1 then
        later(function()
          if contextNode then R.focus(s,contextNode.id) end
          s.mode="mix"
        end)
      end
    end
    local y=body+76
    front(L,w);caption("MACRO BANK",L+10,body,100,rose)
    if key("NAME",X-76,body+5,58,24,nil,activeMacro.link)==1 then later(function()
      local name=self:ask("MACRO","Name",activeMacro.name)
      if name and name~="" then activeMacro.name=name;R.persist(s) end
    end) end
    local rows=clamp((B-y-6)//47,1,8)
    local h=min(65,(B-y-6)//rows)
    local lo,hi=window("bank",8,rows,L+2,y,w-4,B-y-6)
    for i=lo,hi do
      local m=s.macros[i]
      if m.link then
        local src=R.sourcePin(s,i)
        if src then m.val=R.getValue(s,src) or m.val end
      end
      local cy=y+(i-lo)*h
      local c=lamp[(i-1)%4+1]
      local a=s.macro==i
      rect(L+6,cy,w-18,h-3,a and active or rail)
      rect(L+6,cy,3,h-3,c)
      txt(fmt("%02d   %s",i,m.name),L+16,cy,w-79,h-23,16,a and rose or ink,0,true)
      txt(fmt("%.0f%%",m.val*100),X-75,cy,50,h-23,14,c,1,true)
      if hit(L+6,cy,w-18,h-3) and left then
        later(function()
          s.macro=i;s.macroTarget=1;s.scroll.targets=0
          local b=s.macros[i].targets[1]
          if b and s.nodes[b.id] then R.focus(s,b.id) end
        end)
      end
      if #m.targets>0 then control(L+20,cy+h-15,w-47,c,nil,i)
      else rect(L+20,cy+h-16,w-47,3,soft) end
    end
    front(X,cW)
    caption("TARGETS",X+10,body,78,aqua)
    contextBar(X,body+36,cW)
    txt(activeMacro.name,X+111,body,cW-212,35,17,ink,0,true)
    if key(activeMacro.link and "UNLINK" or "LINK",X+cW-88,body+5,76,24,activeMacro.link and "mint" or "normal",#activeMacro.targets==0)==1 then
      later(function() R.link(s,s.macro) end)
    end
    local list=activeMacro.targets
    local nr=max(1,(B-y-37)//62)
    if s.drag and s.drag.target and now>=(s.drag.nextScroll or 0) and mx>=X and mx<Z then
      if my<y then s.scroll.targets=(s.scroll.targets or 0)-1
      elseif my>y+nr*62 then s.scroll.targets=(s.scroll.targets or 0)+1 end
      s.drag.nextScroll=now+.22
    end
    lo,hi=window("targets",#list,nr,X+2,y,cW-4,B-y-37)
    if #list==0 then txt("Select a pin on the right to map",X,y,cW,B-y-40,16,dim,.5) end
    for i=lo,hi do
      local b=list[i];local n=s.nodes[b.id]
      local cy=y+(i-lo)*62
      local _,value=R.getValue(s,b)
      rect(X+6,cy,cW-18,59,rail)
      grip(X+13,cy+24,dim)
      local role=b.role and b.role~="" and b.role
      txt(n and n.path or "Unavailable",X+28,cy+2,cW-182,23,14,dim)
      txt((role and role.."  /  " or "")..b.name.."   /   "..value,X+28,cy+25,cW-240,29,15,ink,0,true)
      if key("ROLE",X+cW-149,cy+3,54,21,role and "normal" or nil)==1 then
        later(function() R.targetEdit(s,s.macro,b) end)
      end
      if left and hit(X+6,cy,21,59) then s.drag={target=b,index=i,macroIndex=s.macro} end
      if s.drag and s.drag.target and hit(X+6,cy,cW-18,62) then
        local below=my>=cy+31
        local slot=i+(below and 1 or 0)
        drop={to=slot-(slot>s.drag.index and 1 or 0)}
        rect(X+7,cy+(below and 60 or -1),cW-19,2,aqua)
      end
      txt(fmt("%g > %g %%",b.lo*100,b.hi*100),X+cW-208,cy+25,94,28,14,gold,.5)
      if key("RANGE",X+cW-112,cy+29,59,22,nil,activeMacro.link)==1 then later(function() R.mapParam(s,b,s.macro) end) end
      if key("X",X+cW-47,cy+29,28,22,nil,activeMacro.link)==1 then later(function() table.remove(list,i);R.persist(s) end) end
      if key((b.curve or "linear"):upper(),X+cW-91,cy+3,72,21,"normal",activeMacro.link)==1 then
        b.curve=({linear="slow",slow="fast",fast="smooth",smooth="linear"})[b.curve or "linear"]
        R.persist(s)
      end
      if left and n and hit(X+28,cy,cW-246,55) then
        s.macroTarget=i
        R.focus(s,n.id)
        R.editor(s,n)
      end
    end
    txt(activeMacro.link and "REAPER link   /   Automate on the outer container" or
      root.kids[1].trim and "Direct   /   LINK for linear VST targets" or "Direct   /   LINK needs MIX+ on the root rack",X+12,B-34,cW-24,30,14,dim)
    front(Z,Cw);caption("PINNED",Z+10,body,78,gold)
    if key("MIX",right-66,body+5,56,24,"normal")==1 then later(function()
      if contextNode then R.focus(s,contextNode.id) end
      s.mode="mix"
    end) end
    local pins={}
    for _,n in ipairs(s.order) do
      if R.inside(n,root) then for _,b in ipairs(s.pins[n.id] or {}) do pins[#pins+1]=b end end
    end
    if #pins==0 then txt("Use LEARN or PARAMS in MIX",Z+10,y,Cw-20,B-y,15,dim,.5) end
    lo,hi=window("links",#pins,max(1,(B-y-7)//51),Z+2,y,Cw-4,B-y-7)
    for i=lo,hi do
      local b=pins[i];local cy=y+(i-lo)*51
      local hot=hit(Z+7,cy,Cw-21,48)
      rect(Z+7,cy,Cw-21,48,hot and active or rail)
      txt(s.nodes[b.id].parent.name.."  /  "..s.nodes[b.id].name,Z+14,cy,Cw-34,22,13,dim)
      txt(b.name,Z+14,cy+20,Cw-69,26,15,ink,0,true)
      chip("+",right-48,cy+23,26,aqua,hot)
      if left and hot then later(function() R.mapParam(s,b,s.macro) end) end
    end
  end
  self.rackNext=nil
  focus.backdrop(260,W,B-252)
  panel(10,260,W-20,35,rail,edge)
  if self.singlePage then
    focus.singleNav(self,"FX RACK")
    if self.activeRack~=s then return end
  end
  if focus.backKey(self,navX,R.parent(s)) then
    s.learn=nil
    R.back(s)
    return
  end
  if s.pick then browser(s.pick)
  else
    local x=navX+103
    rect(x,270,4,15,get_track_color_rgb(s.tr) or gold)
    local nested=rack~=root
    txt(fmt("%02d   %s",get_tr_num(s.tr,"IP_TRACKNUMBER",0),self:trackLabel(s.tr)),x+12,263,nested and 182 or W-x-35,29,16,ink,0,true)
    if nested then txt("/   "..rack.path,x+202,263,W-x-225,29,15,dim) end
    header()
    if macro then macros()
    else
      if map then mapView() else mixView() end
      inspector()
    end
  end
  if fit.navPart then
    local p=fit.parts[#fit.parts]
    local top,h=p[2],p[4]
    local limit=fit.editorMin-H
    local thumb=floor(h*h/(h+limit))
    local at=top-Y
    if not self.down then s.viewGrab=nil end
    if not s.drag then
      if left and hit(W-10,top,10,h) then s.viewGrab=true end
      if s.viewGrab then
        s.viewY=clamp(floor((my-top-thumb/2)*limit/(h-thumb)+.5),0,limit)
      elseif wheel~=0 and my>=260 and not wheelUsed and not self.shift then
        s.viewY=clamp(at+wheel*48,0,limit)
      end
    end
    rect(W-9,top,8,h,deep)
    rect(W-8,top+floor(at*(h-thumb)/limit),6,thumb,s.viewGrab and rose or lilac)
  end
  local d=s.drag
  if d and d.x and d.w then R.apply(s,d,(mx-d.x)/d.w) end
  if d and d.id and self.down then
    s.message=(s.copy and "COPY   " or "MOVE   ")..d.label.."   >   "..(drop and s.nodes[drop.pid].name or "Drop on chain or slot")
    s.untilTime=now+.1
  end
  if d and not self.down then
    R.endDrag(s)
    if d.target and drop and drop.to and d.index~=drop.to then
      R.targetEdit(s,d.macroIndex,d.target,drop.to)
    elseif d.id and drop and (abs(mx-d.fromX)+abs(my-d.fromY)>4) then
      local id
      local copy=d.copy or s.copy
      if R.change(s,copy and "Copy" or "Move",function()
        assert(d.version==r.GetProjectStateChangeCount(0),"Project changed / drag again")
        local dest=R.at(s,drop.pid)
        local from=R.at(s,d.id)
        assert(dest.kind=="chain" and from.parent.kind=="chain" and from.kind~="trim" and
          R.inside(dest,s.nodes[s.root]) and R.inside(from,s.nodes[s.root]) and
          drop.pos<=R.size(dest)+1,"Chain changed")
        id=R.move(s,d.id,drop.pid,drop.pos,copy)
      end) then R.focus(s,id) end
    end
  end
  if s.monitor then
    s.message=(s.monitor.hold and "LISTEN   /   Release to restore" or "SOLO   /   Esc to restore")
    s.untilTime=now+.08
  end
  if s.untilTime and now<s.untilTime and not s.pick and not self.search then
    local x=W>=1130 and 492 or 371
    local width=W-x-316
    for i=#self.rackText,1,-1 do
      local a=self.rackText[i]
      if a[3]>=Y and a[3]<body and a[2]>=x and a[2]<x+width then table.remove(self.rackText,i) end
    end
    rect(x,Y+5,width,30,deep)
    txt(s.message,x+5,Y+5,width-10,30,15,gold,.5,true)
  end
  if action then action() end
end
