local function hit(self,_,object,i)
  if object.dir then self:toggleFolder(object,i+1)
  else self:beginDrop("SAMPLE",nil,object,object.name) end
end
local function key(self,_,ch,x,y)
  return (ch==30064 or ch==1685026670) and self:stepSample(ch,x,y)
end

local function draw(self,_,c)
  self:syncMetaTempo()
  self:scanFiles()
  local x,w,height,expanded,k,offsets,full=c.x,c.w,c.height,c.expanded,c.k,self.offsets,#self.fileRows
  local footer=0
  local top,available,rows,rowH
  top=expanded and 326 or 331
  if expanded and (height>=188 or self.sampleMini) then
    top=focus.shelfY(self,height)+(height>=188 and self:pageState("BASKET").open and focus.shelfHeight(height) or 0)
  end
  available=height-(top-260)-10
  if not expanded and available>=66 and self.directory and (self.fileDeep or self.hasAudio) then
    footer=available>=112 and min(84,max(64,floor(available*.41))) or 25
    available=available-footer-3
  end
  rows=max(1,min(64,floor(available/(expanded and focus.sizes[self.sampleSize]+(available<90 and 8 or 10) or 21))))
  rowH=min(expanded and 38 or 32,floor(available/rows))
  if self.sample and (self.keepSample or expanded and self.sampleRows and rows<self.sampleRows) then
    for i=offsets[k]+1,min(full,offsets[k]+(self.sampleRows or 0)) do
      if self.fileRows[i].path==self.sample.path then offsets[k]=max(offsets[k],i-rows);break end
    end
  end
  self.keepSample=nil
  self.sampleTop,self.sampleRows,self.sampleH=top,rows,rowH
  self.sampleLeft,self.sampleRight=x,x+w-16
  self.waveY,self.waveHeight=top+available+3,footer
  if self.restoreOffset and (not self.searchBusy or full>=self.restoreOffset+rows) then
    offsets[k],self.restoreOffset=self.restoreOffset,nil
  end
  if self.folderAnchor and not self.fileDeep then
    local i=self.folderAnchor
    offsets[k]=max(offsets[k],i+1-rows)
    if not (self.fileRows[i] and self.fileRows[i].reading) then self.folderAnchor=nil end
  end
  if self.fileReveal then
    offsets[k]=max(0,self.fileReveal-1-rows//2)
    self.fileReveal=nil
  end

  c.top,c.available,c.rows,c.rowH=top,available,rows,rowH
  if not c:begin(full) then return end
  local dark,ink,dim,line,stripe=night.on,c.ink,c.dim,c.line,c.stripe
  if expanded then
    focus.range(self,c.at,rows,full)
    focus.list(self,x,w,top,available,c.at,rowH,rows,ink,dim,line,stripe)
    return
  end
  sampleBar(self,x,w,c.range,ink,dim,footer<64 and (self.fileDeep or self.hasAudio))
  if #self.fileRows~=full then return end
  waveform(self,x+4,top+available+3,w-8,footer,ink,dim,stripe)
  if #self.fileRows~=full then return end
  if full==0 then
    if not self.directory then
      local cy=top+floor(available/2)
      if self:key(x+floor((w-146)/2),cy-10,146,20,"OPEN LIBRARY","rose","CHOOSE A FOLDER")==1 then
        self:fileFolder()
      end
      if available>=66 then
        self:text("CHOOSE A SAMPLE FOLDER",x+6,cy+17,w-12,dim,true)
      end
      return
    end
    local settled=self.fileDeep and not self.searchBusy
    local badge=not settled and self:sampleIndexBadge(0)
    local idx=self.sampleIdx and self.sampleIdx.idx
    if idx and idx.limited and not self.starSamples and not self.searchBusy then
      return c:empty("INDEX LIMITED ("..string.upper(tostring(idx.limitReason or "ROWS"))..") / PARTIAL")
    end
    return c:empty(self.scan and not self.fileDeep and "READING FOLDER" or badge or self.searchBusy and "SEARCHING SUBFOLDERS" or
      self.starSamples and #self.starPaths==0 and "STAR A SAMPLE TO SAVE IT" or
      self.rootClosed and not self.fileDeep and "CLICK FOLDER NAME TO EXPAND" or
      settled and "NO MATCHES" or "NO AUDIO / CHECK FOLDER")
  end
  for i=c.at,c.finish do
    local object=self.fileRows[i+1]
    local active=self.sample and object.path==self.sample.path
    local indent=self.fileDeep and 0 or min(8,object.depth or 0)*(w>=400 and 13 or 10)
    local value=object.dir and (object.reading and "..." or object.open and tostring(#object.children) or "")
      or object.category~="OTHER" and object.category or object.type
    local color=object.dir and c.accent or c.accents[2]
    local tip=object.dir and "EXPAND / FOLD / RIGHT: OPEN FOLDER" or self.fileDeep and "RIGHT: REVEAL IN FOLDER" or "CLICK: PLAY / DRAG: INSERT"
    if not object.dir then tip=tip.."  ·  "..self:metaTagText(object.path,object) end
    local hot,cy,y=c:row(i,tip,active,nil,nil,object.dir)
    if indent>0 then rect(x+11+indent-8,y,1,rowH,line) end
    if active then rect(x+3,y,2,rowH-1,dark and PINK or RASPBERRY) end
    if object.dir then
      local dx=x+8+indent
      for j=0,3 do
        if object.open then rect(dx+j,cy+2+j,7-2*j,1,dim)
        else rect(dx+1+j,cy+j,1,7-2*j,dim) end
      end
      folderIcon(dx+10,cy,dark)
      if hot and self.right then self:fileFolder(object.path);return end
    else
      if sampleStar(self,object,x+10+indent,y,rowH,dim) then return end
      if self.playingFile==object.path then rect(x+6,cy-2,2,11,color) end
    end
    local pad=38+indent
    local room=c.right-x-pad-(object.dir and max(24,15+px_w(value,1)) or 57)
    self:text(fileLabel(self,object.name,room),x+pad,cy,room,object.dir and (dark and YELLOW or PLUM) or ink)
    if hot and self.right and not object.dir and self.fileDeep then self:revealSample(object);return end
    px_r(value,c.right-10,cy,1,object.dir and dim or color)
    if hot and self.left and self:same() then ui.hit(self,"SAMPLES",object,i);return end
  end
end

ui.register{id="SAMPLES",title="SAMPLES",slot="embedded",draw=draw,hit=hit,key=key}
