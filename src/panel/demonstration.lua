-- One user-chosen target, two explicit reads. Nothing runs while editing.
-- Keep the first sample private. Share only the reviewed, bounded delta.
do
  local wire=(function()
--@@OBSERVATION_WIRE@@
  end)()
  local kinds={track="轨道",tracks="多轨",fx="效果器",param="参数",send="发送",item="片段",envelope="包络",note="音符"}
  local errors={stale="目标已变化，请重新指认",unavailable="数据暂不可读，请稍后再试",
    ambiguous="目标不唯一",unsupported="请选择轨道、效果器、参数或发送",
    limit="内容过多，请缩小示范范围",timeout="读取超时，请缩小示范范围"}
  local function preview(c)
    local a,b=c.before,c.after
    if c.kind=="param" then
      local function value(x)
        return x.display and x.display~="" and label(x.display) or string.format("%.5g",x.value_normalized)
      end
      local left,right=value(a),value(b)
      if left==right and a.value_normalized~=b.value_normalized then
        left,right=tostring(a.value_normalized),tostring(b.value_normalized)
        if left==right then left,right=string.format("%.17g",a.value_normalized),string.format("%.17g",b.value_normalized) end
      end
      return label(b.name).."  "..left.." → "..right
    end
    local v=b or a
    local name=kinds[c.kind]..(v.name and "  "..label(v.name) or "")
    if not a or not b then return name..(b and "  新增" or "  移除") end
    if a.gain_linear~=b.gain_linear then
      local function db(t) return t.silent_gain and "−∞" or string.format("%.2f",t.gain_db) end
      return name.."  "..db(a).." → "..db(b).." dB"
    end
    if a.pan~=b.pan then return name..string.format("  声像 %.3f → %.3f",a.pan,b.pan) end
    return name.."  已变化"
  end
  function P:demoLabel()
    if self.demoKey then
      return self.demo and "结束示范…  ·  查看变化再分享" or
        self.sharedDemo and "我的示范…  ·  已分享 "..self.sharedDemo.count.." 项变化" or "给对方示范…"
    end
  end
  function P:demoMenu(mode,x)
    local token,key,pending=self.token,self.demoKey,self.demo
    local function valid()
      return token and self.token==token and self.demo==pending and fit.pointMode()==mode
        and work:same() and self.project==work.proj and call("demo_key")==key
    end
    if not valid() then return fail("unavailable") end
    local rows,choices={},{}
    local function option(text,action)
      rows[#rows+1]=text
      choices[#rows]=action
    end
    local function withdraw()
      local reply=call("demo_clear")
      if reply~="ok" then return lost(reply) end
      self.demo,self.sharedDemo=nil,nil
      return true
    end
    local function showError(why)
      rows[#rows+1]="#"..(errors[why] or errors.unavailable)
    end
    if pending then
      rows[1]="#本次示范  ·  "..pending.title
      local after,why=model.observePoint(self.project,pending.before.payload,pending.before)
      local data,packed
      if after then data,why=model.pointChanges(pending.before,after,key) end
      if data then
        data.state="ok"
        packed=wire.pack(data,wire.shared)
        why="limit"
      end
      if packed then
        local n=data.change_count
        rows[#rows+1]=n==0 and "#所查范围没有净变化" or "#本次净变化  "..n.." 项"..(n>6 and "（仅预览前 6 项）" or "")
        for i=1,min(n,6) do rows[#rows+1]="#  "..preview(data.changes[i]) end
        rows[#rows+1]="#分享后，本工程已连接的客户端可按需读取全部变化；不含音频"
        option("分享这次变化，结束示范",function()
          local checked,reason=model.observePoint(self.project,after.payload,after,true)
          if not checked or not valid() then return fail(reason or "stale") end
          local reply=call("demo_share",packed)
          if reply~="ok" then return lost(reply) end
          self.demo,self.sharedDemo=nil,{count=n,title=pending.title}
          work:notice("DEMO / SHARED "..n)
        end)
      else showError(why) end
      option("继续调整，先不分享",function() end)
      option("放弃示范，清除起点",function() self.demo=nil;work:notice("DEMO / DISCARDED") end)
    else
      if self.sharedDemo then
        rows[1]="#已分享  ·  "..self.sharedDemo.title.."  ·  "..self.sharedDemo.count.." 项变化"
        option("撤回我的示范",function() if withdraw() then work:notice("DEMO / WITHDRAWN") end end)
        rows[#rows+1]="#开始新示范会撤回上次分享"
      end
      rows[#rows+1]="#只比对指定目标的起点与终点，双指认不含参考对象"
      local function offer(text,payload,incoming)
        local obj=contents(payload)
        if not obj or obj.mark or obj.area then return end
        local title=summary(obj)
        option("从"..text.."开始示范  ·  "..title,function()
          if incoming and call("get")~=incoming or not incoming and self.sent~=payload then return fail("stale") end
          local before,why=model.observePoint(self.project,obj.payload)
          if not before then
            if why=="limit" or why=="timeout" then return work:notice("DEMO / USE A SMALLER TARGET") end
            return fail(why)
          end
          if not valid() or not withdraw() then return end
          self.demo={before=before,title=title}
          work:notice("DEMO / ADJUST THEN OPEN MCP")
        end)
        describe(rows,obj)
      end
      offer("我的指认",self.sent)
      local incoming=call("get")
      offer("对方的指认",incoming:match("^%d+ (.+)$"),incoming)
      rows[#rows+1]="#中键或 "..(onMac and "Option" or "Alt").."+单击轨道、FX、参数或发送可指认目标"
      rows[#rows+1]="#轨道包含混音、关联发送、FX、片段与基础包络；只看旋钮请指参数"
      rows[#rows+1]="#开始后请自行调整，再从 MCP 菜单查看是否分享"
    end
    rows[#rows+1]="#关闭掌机会清除本次示范；试听声音需单独授权"
    GFX.x,GFX.y=fit:point(x,23)
    local picked=choices[GFX.showmenu(table.concat(rows,"|"))]
    if not picked then return end
    if not valid() then return fail("unavailable") end
    picked()
  end
end
