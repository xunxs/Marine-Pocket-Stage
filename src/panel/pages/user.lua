local function draw(self,state,ctx)
  local x,w=ctx.x,ctx.w
  -- Compact labels should keep the words that distinguish sibling
  -- actions, e.g. "Render stems" and "Render selection".
  local prefixes={}
  for _,s in ipairs(self.slots) do
    local head=s.label:match("^(%S+)%s+")
    if head and s.key~="" then prefixes[head]=(prefixes[head] or 0)+1 end
  end
  for i=1,8 do
    local bx,bw=cell(x,w+3,(i-1)%4+1,4)
    local s=self.slots[i]
    local id,label=self:command(i)
    local busy=self.picker==i
    local empty=s.key==""
    local name=s.label~="" and s.label or label or s.key
    local room=keyRoom(bx,bw)
    local head,rest=name:match("^(%S+)%s+(.+)")
    local short=name
    if head and prefixes[head] and prefixes[head]>1 and size(name)>room and size(rest)>16 then short=rest end
    local caption=busy and "..." or empty and "+ "..i or id and keyName(short,room) or "LOST"
    local tip=busy and "PICK AN ACTION" or empty and "BIND ACTION" or
      not id and ("ACTION MISSING / "..name.." / RIGHT BIND") or
      name..(name==label and "" or " / "..label).." / RIGHT BIND"
    local k=self:key(bx,i<=4 and 194 or 222,bw,23,caption,
      busy and "gold" or empty and "slot" or not id and "missing" or "normal",tip)
    -- A secondary press is for binding. Do not run the action if the
    -- primary button goes down while the secondary is still held.
    if k and (fit:buttons()&3)~=3 then ui.hit(self,"USER",i,k==2) end
  end
end

ui.register{
  id="USER",title="USER",order=60,hint="RIGHT: BIND ACTION",
  hit=function(self,_,i,right) self:user(i,right) end,
  draw=draw,
}
