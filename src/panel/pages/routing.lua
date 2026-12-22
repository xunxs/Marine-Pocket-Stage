local function route(self,tr,i,ns,nr)
  local kind=i<ns and 0 or i<ns+nr and -1 or 1
  local idx=i-(kind==0 and 0 or kind==-1 and ns or ns+nr)
  local dest=kind~=1 and r.GetTrackSendInfo_Value(tr,kind,idx,kind==0 and "P_DESTTRACK" or "P_SRCTRACK")
  local tag=kind==0 and "TO" or kind==-1 and "IN" or "HW"
  local label=dest and self:trackLabel(dest) or ("HARDWARE SEND "..(idx+1))
  if kind==1 and r.GetTrackSendName then
    local ok,s=r.GetTrackSendName(tr,idx)
    if ok and s and s~="" then label=s end
  end
  local mute=r.GetTrackSendInfo_Value(tr,kind,idx,"B_MUTE")==1
  return tag,label,mute,dest,kind,idx
end

local function hit(self,_,target)
  if not self.lock and self:validTrack(target) then self:jumpTrack(tostring(floor(get_tr_num(target,"IP_TRACKNUMBER",0))))
  else self:notice("UNPIN TO SWITCH") end
end

local function draw(self,state,c)
  local tr=c.tr
  local ns=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,0) or 0
  local nr=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,-1) or 0
  local nh=tr and r.GetTrackNumSends and r.GetTrackNumSends(tr,1) or 0
  c.query,c.searchTitle,c.searchTip=state.query,"FIND ROUTE","输入源轨、目标轨或输出名"
  local n,indices=c:filtered(state,ns+nr+nh,function(i)
    local tag,label,mute=route(self,tr,i,ns,nr)
    return (not state.kind or state.kind==tag) and
           (not state.mode or state.mode==(mute and "MUTED" or "ACTIVE")),label
  end)
  if not c:begin(n) then return end
  if c.wide then
    local bw=min(94,floor(c.room*.46))
    if c:filterChip("ROUTES","kind",bw,"SEND / RECEIVE / HARDWARE","所有路由 / ALL ROUTES",
                    {"TO","IN","HW"},{"发送 / SEND","接收 / RECEIVE","硬件输出 / HARDWARE"}) then return end
    if c:filterChip("STATE","mode",min(99,c.room-bw-4),"FILTER STATUS","所有状态 / ALL STATES",
                    {"ACTIVE","MUTED"}) then return end
  end
  if n==0 then return c:empty(indices and "NO MATCHES" or tr and "NO SENDS OR RECEIVES" or "SELECT A TRACK") end
  for i=c.at,c.finish do
    local real=indices and indices[i+1] or i
    local index,label,mute,target,kind,idx=route(self,tr,real,ns,nr)
    local value=mute and "MUTE" or db(r.GetTrackSendInfo_Value(tr,kind,idx,"D_VOL"))
    local color=mute and CORAL or kind==0 and c.accents[2] or kind==-1 and c.accents[1] or c.accent
    local hot,cy=c:row(i,c.wide and target and "GO TO CONNECTED TRACK",nil,index)
    c:label(cy,index,label,color,value)
    if hot and self.left and self:same() then ui.hit(self,"ROUTING",target) end
  end
end

ui.register{id="ROUTING",title="ROUTING",slot="embedded",state=function() return {query=""} end,draw=draw,hit=hit}
