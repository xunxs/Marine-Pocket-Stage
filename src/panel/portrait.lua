-- Windows portrait deck. All physical targets have one source rectangle shared
-- by the input, menu positioning, captured drag and direct drawing passes.
function fit:portraitLayout()
  self.portrait=nil
  if not (self.pocket and self.sideTabs and not self.focused and self.hh>self.ww and self.ww>=340
    and self.hh>=560 and self.ratio==1 and self.parts[2] and self.parts[1][3]==513 and self.parts[2][2]==2) then return end
  local y=self.parts[2][6]+self.parts[2][8]
  local w,h=self.ww,self.sideTabs[6]-y
  if h<158 then return end
  self:controls()
  local x=clamp(w//58,6,12)
  local wide=w>=440
  local right=w-x
  local full=right-x
  local K,S,B=clamp(h//6,28,39),clamp(h//10,16,22),clamp(floor(h*.38+.5),65,91)
  local D=h-K-S-B
  local top,low=y+3,y+D
  local mid=w//2
  local rsize=floor(full*.334)
  local rx,l,lw=right-rsize,x+9,rsize-9
  local ah=D-5
  local aw=min((mid-l-lw-1)*2,floor(ah*1.98))
  local ax=mid-aw//2
  local by=top+ah-ah//5
  local bsW=wide and 58 or 43
  local rw=rsize-9
  local tapW,tapH=wide and 53 or 39,wide and 26 or 23
  local ty=top+floor(.704*ah)
  local tx=right-tapW-8
  local sigW=wide and 43 or 31
  local sy,start,length=low+S//2,x+41,full-85
  local ky,kh=low+S,K-3
  local split=x+floor(full*.505)
  local gap=wide and 4 or 3
  local from=split+gap
  local bottom,row=y+h-3,ky+K+1
  local space,meterW,channelW=bottom-row,split-x-gap,right-from
  local th=wide and 22 or 19
  local chanLeft,chanRight=from+4,right-4
  local chanW=chanRight-chanLeft
  local height=(space-7)//3
  local head=row+3
  local prev,pin=wide and 23 or 19,wide and 40 or 31
  local pinX=chanRight-prev-pin-3
  local colorX=chanLeft+prev+4
  local line2=head+height+2
  local bw=chanW-(wide and 59 or min(51,46+max(0,w-340)//4))
  local line3=line2+height+2
  local len=chanW-(wide and 93 or 75)
  local rack=self.parts[#self.parts]
  local parts={self.parts[1],self.parts[2]}
  local a={tabs={},caps={},keys={},strip={},w=w,h=h,y=y,x=x,right=right,full=full,wide=wide,
    top=top,low=low,D=D,rx=rx,mid=mid,l=l,lw=lw,ah=ah,aw=aw,ax=ax,by=by,bsW=bsW,rw=rw,
    sigW=sigW,ty=ty,tx=tx,tapW=tapW,tapH=tapH,sy=sy,start=start,length=length,S=S,
    row=row,meterW=meterW,space=space,th=th,from=from,channelW=channelW,chanLeft=chanLeft,
    chanRight=chanRight,chanW=chanW,height=height,head=head,pinX=pinX,colorX=colorX,
    line2=line2,bw=bw,line3=line3,len=len}
  local function add(lx,ly,sw,sh,xx,yy,ww,hh,native)
    local p={lx,ly,sw,sh,xx,yy,ww,hh,portrait=not native}
    parts[#parts+1]=p
    return p
  end
  local function put(b,xx,yy,ww,hh)
    return add(b.x,b.y,b.w,b.h,xx,yy,ww,hh)
  end
  a.clock=add(226,33,210,42,l,top+1,lw,by-top-10)
  a.back=add(839,40,72,30,l+lw-bsW,by-8,bsW,17)
  a.art=put(C_ART,ax,top+1,aw,ah)
  a.bpm=put(C_BPM,rx,top+1,rw,ty-tapH//2-top-2)
  a.tap=put(C_VSTAGE,tx,ty-tapH//2,tapW,tapH)
  a.signature=add(719,33,49,17,rx,ty-tapH//2,sigW,tapH)
  a.beats=add(676,52,163,18,rx+sigW,ty-tapH//2,tx-rx-sigW-2,tapH)
  a.seek=put(C_SEEK,start-4,low,length+8,S)
  for i,b in ipairs(CBTNS) do
    local left=x+(split-x)*(i-1)//5
    a.keys[i]=put(b,left,ky,x+(split-x)*i//5-left-gap,kh)
  end
  for i,p in ipairs(CPIL) do
    local left=from+(right-from+gap)*(i-1)//4
    a.keys[i+5]=put(p,left,ky,from+(right-from+gap)*i//4-left-gap,kh)
  end
  local off=0
  local weights=wide and {12,19,15,12,21,21} or {12,20,15,11,21,21}
  for i,weight in ipairs(weights) do
    local left=x+2+(meterW-4)*off//100
    off=off+weight
    local sw=self.meter-18
    local dx=sw*(i-1)//6
    a.tabs[i]=add(229+dx,172,sw*i//6-dx-3,18,left,row+2,x+2+(meterW-4)*off//100-left-1,th-1)
  end
  -- Preserve the complete native subpage (meters, scope, FX, cues and user keys).
  a.live=add(224,191,self.meter-10,59,x+2,row+th+2,meterW-4,space-th-4,true)
  a.prev=put(C_TR_PREV,chanLeft,head,prev,height)
  a.pin=add(C_TR_TITLE.x+C_TR_TITLE.w-39,175,38,18,pinX,head,pin,height)
  a.next=put(C_TR_NEXT,chanRight-prev,head,prev,height)
  a.title=add(C_TR_TITLE.x,174,C_TR_TITLE.w-39,20,colorX-2,head,pinX-colorX-1,height)
  local off=0
  local sizes=wide and {16,16,16,25,27} or {15,15,15,28,27}
  local envX=C_TR_FX.x+C_TR_FX.w+4
  for i,box in ipairs({C_TR_ARM,C_TR_MUTE,C_TR_SOLO,C_TR_FX,{x=envX,y=198,w=854-envX,h=21}}) do
    local left=chanLeft+bw*off//100
    off=off+sizes[i]
    a.strip[i]=put(box,left,line2,chanLeft+bw*off//100-left-2,height)
  end
  a.vol=put(C_TR_VOL,chanLeft,line3,len,height-1)
  a.pan=put(C_TR_PAN,chanLeft+len+6,line3,wide and 37 or 31,height-1)
  parts[#parts+1]=self.sideTabs
  parts[#parts+1]=rack
  self.parts,self.portrait=parts,a
end

do
  local normalFace={
    ["0"]=parse_pattern("0111110/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/0111110"),
    ["1"]=parse_pattern("00110/01110/10110/00110/00110/00110/00110/00110/00110/11111"),
    ["2"]=parse_pattern("0111110/1100011/0000011/0000011/0000110/0001100/0011000/0110000/1100000/1111111"),
    ["3"]=parse_pattern("1111110/0000011/0000011/0000011/0011110/0000011/0000011/0000011/0000011/1111110"),
    ["4"]=parse_pattern("0000110/0001110/0011110/0110110/1100110/1100110/1111111/0000110/0000110/0000110"),
    ["5"]=parse_pattern("1111111/1100000/1100000/1100000/1111110/0000011/0000011/0000011/0000011/1111110"),
    ["6"]=parse_pattern("0111110/1100000/1100000/1100000/1111110/1100011/1100011/1100011/1100011/0111110"),
    ["7"]=parse_pattern("1111111/0000011/0000011/0000110/0000110/0001100/0001100/0011000/0011000/0011000"),
    ["8"]=parse_pattern("0111110/1100011/1100011/1100011/0111110/1100011/1100011/1100011/1100011/0111110"),
    ["9"]=parse_pattern("0111110/1100011/1100011/1100011/1100011/0111111/0000011/0000011/0000011/0111110"),
    ["A"]=parse_pattern("0111110/1100011/1100011/1100011/1100011/1111111/1100011/1100011/1100011/1100011"),
    ["B"]=parse_pattern("1111110/1100011/1100011/1100011/1111110/1100011/1100011/1100011/1100011/1111110"),
    ["C"]=parse_pattern("0111110/1100011/1100000/1100000/1100000/1100000/1100000/1100000/1100011/0111110"),
    ["D"]=parse_pattern("1111100/1100110/1100011/1100011/1100011/1100011/1100011/1100011/1100110/1111100"),
    ["E"]=parse_pattern("1111111/1100000/1100000/1100000/1111110/1100000/1100000/1100000/1100000/1111111"),
    ["F"]=parse_pattern("1111111/1100000/1100000/1100000/1111110/1100000/1100000/1100000/1100000/1100000"),
    ["G"]=parse_pattern("0111110/1100011/1100000/1100000/1100000/1101111/1100011/1100011/1100011/0111110"),
    ["H"]=parse_pattern("1100011/1100011/1100011/1100011/1111111/1100011/1100011/1100011/1100011/1100011"),
    ["I"]=parse_pattern("111111/000110/000110/000110/000110/000110/000110/000110/000110/111111"),
    ["J"]=parse_pattern("0011111/0000011/0000011/0000011/0000011/0000011/0000011/0000011/1100011/0111110"),
    ["K"]=parse_pattern("1100011/1100110/1101100/1111000/1110000/1111000/1101100/1100110/1100011/1100011"),
    ["L"]=parse_pattern("1100000/1100000/1100000/1100000/1100000/1100000/1100000/1100000/1100000/1111111"),
    ["M"]=parse_pattern("1100011/1110111/1111111/1101011/1100011/1100011/1100011/1100011/1100011/1100011"),
    ["N"]=parse_pattern("1100011/1100011/1110011/1110011/1101011/1101011/1100111/1100111/1100011/1100011"),
    ["O"]=parse_pattern("0111110/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/0111110"),
    ["P"]=parse_pattern("1111110/1100011/1100011/1100011/1100011/1111110/1100000/1100000/1100000/1100000"),
    ["Q"]=parse_pattern("0111110/1100011/1100011/1100011/1100011/1100011/1100011/1101011/1100110/0111101"),
    ["R"]=parse_pattern("1111110/1100011/1100011/1100011/1100011/1111110/1101100/1100110/1100011/1100011"),
    ["S"]=parse_pattern("0111111/1100000/1100000/1100000/0111110/0000011/0000011/0000011/0000011/1111110"),
    ["T"]=parse_pattern("11111111/00011000/00011000/00011000/00011000/00011000/00011000/00011000/00011000/00011000"),
    ["U"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/1100011/0111110"),
    ["V"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1100011/0110110/0110110/0011100/0001000"),
    ["W"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1100011/1101011/1111111/1110111/1100011"),
    ["X"]=parse_pattern("1100011/1100011/0110110/0110110/0011100/0011100/0110110/0110110/1100011/1100011"),
    ["Y"]=parse_pattern("1100011/1100011/0110110/0110110/0011100/0001100/0001100/0001100/0001100/0001100"),
    ["Z"]=parse_pattern("1111111/0000011/0000110/0001100/0001100/0011000/0011000/0110000/1100000/1111111"),
    ["+"]=parse_pattern("000000/000000/001100/001100/111111/001100/001100/000000/000000/000000"),
    ["-"]=parse_pattern("00000/00000/00000/00000/11111/00000/00000/00000/00000/00000"),
    ["."]=parse_pattern("00/00/00/00/00/00/00/00/11/11"),
    [" "]=parse_pattern("000/000/000/000/000/000/000/000/000/000"),
    ["#"]=parse_pattern("0010010/0010010/1111111/0010010/0010010/0010010/1111111/0010010/0010010/0010010"),
    ["<"]=parse_pattern("000011/000110/001100/011000/110000/110000/011000/001100/000110/000011"),
    [">"]=parse_pattern("110000/011000/001100/000110/000011/000011/000110/001100/011000/110000"),
    ["/"]=parse_pattern("000011/000011/000110/000110/001100/001100/011000/011000/110000/110000"),
    ["d"]=parse_pattern("0000011/0000011/0000011/0111111/1100011/1100011/1100011/1100011/1100011/0111111")
  }
  local smallFace={
    ["0"]=parse_pattern("011110/110011/110011/110011/110011/110011/110011/110011/011110"),
    ["1"]=parse_pattern("00110/01110/10110/00110/00110/00110/00110/00110/11111"),
    ["2"]=parse_pattern("011110/110011/000011/000110/001100/011000/110000/110000/111111"),
    ["3"]=parse_pattern("111110/000011/000011/000011/011110/000011/000011/000011/111110"),
    ["4"]=parse_pattern("000110/001110/011110/110110/110110/111111/000110/000110/000110"),
    ["5"]=parse_pattern("111111/110000/110000/110000/111110/000011/000011/000011/111110"),
    ["6"]=parse_pattern("011110/110000/110000/110000/111110/110011/110011/110011/011110"),
    ["7"]=parse_pattern("111111/000011/000011/000110/000110/001100/001100/011000/011000"),
    ["8"]=parse_pattern("011110/110011/110011/110011/011110/110011/110011/110011/011110"),
    ["9"]=parse_pattern("011110/110011/110011/110011/011111/000011/000011/000011/011110"),
    ["A"]=parse_pattern("011110/110011/110011/110011/111111/110011/110011/110011/110011"),
    ["B"]=parse_pattern("111110/110011/110011/110011/111110/110011/110011/110011/111110"),
    ["C"]=parse_pattern("011111/110000/110000/110000/110000/110000/110000/110000/011111"),
    ["D"]=parse_pattern("111110/110011/110011/110011/110011/110011/110011/110011/111110"),
    ["E"]=parse_pattern("111111/110000/110000/110000/111110/110000/110000/110000/111111"),
    ["F"]=parse_pattern("111111/110000/110000/110000/111110/110000/110000/110000/110000"),
    ["G"]=parse_pattern("011111/110000/110000/110000/110111/110011/110011/110011/011110"),
    ["H"]=parse_pattern("110011/110011/110011/110011/111111/110011/110011/110011/110011"),
    ["I"]=parse_pattern("111111/001100/001100/001100/001100/001100/001100/001100/111111"),
    ["J"]=parse_pattern("011111/000011/000011/000011/000011/000011/000011/110011/011110"),
    ["K"]=parse_pattern("110011/110011/110110/111100/111000/111100/110110/110011/110011"),
    ["L"]=parse_pattern("110000/110000/110000/110000/110000/110000/110000/110000/111111"),
    ["M"]=parse_pattern("1100011/1110111/1101011/1101011/1100011/1100011/1100011/1100011/1100011"),
    ["N"]=parse_pattern("1100011/1100011/1110011/1110011/1101011/1100111/1100111/1100011/1100011"),
    ["O"]=parse_pattern("011110/110011/110011/110011/110011/110011/110011/110011/011110"),
    ["P"]=parse_pattern("111110/110011/110011/110011/111110/110000/110000/110000/110000"),
    ["Q"]=parse_pattern("011110/110011/110011/110011/110011/110011/110111/110010/011101"),
    ["R"]=parse_pattern("111110/110011/110011/110011/111110/111100/110110/110011/110011"),
    ["S"]=parse_pattern("011111/110000/110000/110000/011110/000011/000011/000011/111110"),
    ["T"]=parse_pattern("111111/001100/001100/001100/001100/001100/001100/001100/001100"),
    ["U"]=parse_pattern("110011/110011/110011/110011/110011/110011/110011/110011/011110"),
    ["V"]=parse_pattern("110011/110011/110011/110011/110011/110011/110011/011110/001100"),
    ["W"]=parse_pattern("1100011/1100011/1100011/1100011/1100011/1101011/1101011/1110111/1100011"),
    ["X"]=parse_pattern("110011/110011/110011/011110/001100/011110/110011/110011/110011"),
    ["Y"]=parse_pattern("110011/110011/110011/011110/001100/001100/001100/001100/001100"),
    ["Z"]=parse_pattern("111111/000011/000110/000110/001100/011000/011000/110000/111111"),
    ["+"]=parse_pattern("000000/000000/001100/001100/111111/001100/001100/000000/000000"),
    ["-"]=parse_pattern("00000/00000/00000/00000/11111/00000/00000/00000/00000"),
    ["."]=parse_pattern("00/00/00/00/00/00/00/11/11"),
    [" "]=parse_pattern("00/00/00/00/00/00/00/00/00"),
    ["#"]=parse_pattern("01010/01010/11111/01010/01010/11111/01010/01010/01010"),
    ["<"]=parse_pattern("000011/000110/001100/011000/110000/011000/001100/000110/000011"),
    [">"]=parse_pattern("110000/011000/001100/000110/000011/000110/001100/011000/110000"),
    ["/"]=parse_pattern("000011/000011/000110/000110/001100/011000/011000/110000/110000"),
    ["d"]=parse_pattern("000011/000011/000011/011111/110011/110011/110011/110011/011111")
  }
  local normalLower={
    ["a"]=parse_pattern("000000/000000/000000/011110/000011/011111/110011/110011/110011/011111"),
    ["b"]=parse_pattern("110000/110000/110000/111110/110011/110011/110011/110011/110011/111110"),
    ["c"]=parse_pattern("00000/00000/00000/01111/11000/11000/11000/11000/11000/01111"),
    ["d"]=parse_pattern("000011/000011/000011/011111/110011/110011/110011/110011/110011/011111"),
    ["e"]=parse_pattern("000000/000000/000000/011110/110011/110011/111111/110000/110000/011111"),
    ["f"]=parse_pattern("00111/01100/01100/11111/01100/01100/01100/01100/01100/01100"),
    ["g"]=parse_pattern("000000/000000/000000/011111/110011/110011/110011/110011/110011/011111/000011/011110"),
    ["h"]=parse_pattern("110000/110000/110000/111110/110011/110011/110011/110011/110011/110011"),
    ["i"]=parse_pattern("11/00/00/11/11/11/11/11/11/11"),
    ["j"]=parse_pattern("0011/0000/0000/0011/0011/0011/0011/0011/0011/0011/0011/1110"),
    ["k"]=parse_pattern("110000/110000/110000/110011/110110/111100/111000/111100/110110/110011"),
    ["l"]=parse_pattern("11/11/11/11/11/11/11/11/11/11"),
    ["m"]=parse_pattern("00000000/00000000/00000000/11111110/11011011/11011011/11011011/11011011/11011011/11011011"),
    ["n"]=parse_pattern("000000/000000/000000/111110/110011/110011/110011/110011/110011/110011"),
    ["o"]=parse_pattern("000000/000000/000000/011110/110011/110011/110011/110011/110011/011110"),
    ["p"]=parse_pattern("000000/000000/000000/111110/110011/110011/110011/110011/110011/111110/110000/110000"),
    ["q"]=parse_pattern("000000/000000/000000/011111/110011/110011/110011/110011/110011/011111/000011/000011"),
    ["r"]=parse_pattern("00000/00000/00000/01111/11000/11000/11000/11000/11000/11000"),
    ["s"]=parse_pattern("000000/000000/000000/011111/110000/110000/011110/000011/000011/111110"),
    ["t"]=parse_pattern("00000/00000/00000/01100/01100/11111/01100/01100/01100/01100/01100/00111"),
    ["u"]=parse_pattern("000000/000000/000000/110011/110011/110011/110011/110011/110011/011111"),
    ["v"]=parse_pattern("000000/000000/000000/110011/110011/110011/110011/110011/011110/001100"),
    ["w"]=parse_pattern("00000000/00000000/00000000/11011011/11011011/11011011/11011011/11011011/11011011/01111110"),
    ["x"]=parse_pattern("000000/000000/000000/110011/110011/011110/001100/011110/110011/110011"),
    ["y"]=parse_pattern("000000/000000/000000/110011/110011/110011/110011/110011/110011/011111/000011/011110"),
    ["z"]=parse_pattern("000000/000000/000000/111111/000011/000110/001100/011000/110000/111111")
  }
  local smallLower={
    ["a"]=parse_pattern("000000/000000/011110/000011/011111/110011/110011/110011/011111"),
    ["b"]=parse_pattern("110000/110000/111110/110011/110011/110011/110011/110011/111110"),
    ["c"]=parse_pattern("00000/00000/01111/11000/11000/11000/11000/11000/01111"),
    ["d"]=parse_pattern("000011/000011/011111/110011/110011/110011/110011/110011/011111"),
    ["e"]=parse_pattern("000000/000000/011110/110011/110011/111111/110000/110000/011111"),
    ["f"]=parse_pattern("01100/01100/11111/01100/01100/01100/01100/01100/01100"),
    ["g"]=parse_pattern("000000/000000/011111/110011/110011/110011/110011/110011/011111/000011/011110"),
    ["h"]=parse_pattern("110000/110000/111110/110011/110011/110011/110011/110011/110011"),
    ["i"]=parse_pattern("00/00/11/11/11/11/11/11/11"),
    ["j"]=parse_pattern("0000/0000/0011/0011/0011/0011/0011/0011/0011/0011/1110"),
    ["k"]=parse_pattern("110000/110000/110011/110110/111100/111000/111100/110110/110011"),
    ["l"]=parse_pattern("11/11/11/11/11/11/11/11/11"),
    ["m"]=parse_pattern("00000000/00000000/11111110/11011011/11011011/11011011/11011011/11011011/11011011"),
    ["n"]=parse_pattern("000000/000000/111110/110011/110011/110011/110011/110011/110011"),
    ["o"]=parse_pattern("000000/000000/011110/110011/110011/110011/110011/110011/011110"),
    ["p"]=parse_pattern("000000/000000/111110/110011/110011/110011/110011/110011/111110/110000/110000"),
    ["q"]=parse_pattern("000000/000000/011111/110011/110011/110011/110011/110011/011111/000011/000011"),
    ["r"]=parse_pattern("00000/00000/01111/11000/11000/11000/11000/11000/11000"),
    ["s"]=parse_pattern("000000/000000/011111/110000/110000/011110/000011/000011/111110"),
    ["t"]=parse_pattern("00000/00000/01100/01100/11111/01100/01100/01100/01100/01100/00111"),
    ["u"]=parse_pattern("000000/000000/110011/110011/110011/110011/110011/110011/011111"),
    ["v"]=parse_pattern("000000/000000/110011/110011/110011/110011/110011/011110/001100"),
    ["w"]=parse_pattern("00000000/00000000/11011011/11011011/11011011/11011011/11011011/11011011/01111110"),
    ["x"]=parse_pattern("000000/000000/110011/110011/011110/001100/011110/110011/110011"),
    ["y"]=parse_pattern("000000/000000/110011/110011/110011/110011/110011/110011/011111/000011/011110"),
    ["z"]=parse_pattern("000000/000000/111111/000011/000110/001100/011000/110000/111111")
  }

function fit:drawPortrait()
  local a=self.portrait
  if not a or not a.st then return end
  local st,tr=a.st,a.tr
  local wide,x,y,w,h=a.wide,a.x,a.y,a.w,a.h
  local right,full,top,D,ah,aw,ax=a.right,a.full,a.top,a.D,a.ah,a.aw,a.ax
  local l,lw,by,bsW=a.l,a.lw,a.by,a.bsW
  local face=wide and normalFace or smallFace
  local lower=wide and normalLower or smallLower
  local dark=night.on
  local col=dark and night.frost or C(53,48,84)
  local dim=dark and night.soft or C(80,79,123)
  local base=dark and night.bg or C(226,233,251)
  local bed=night.blue and C(16,35,64) or dark and C(33,36,55) or C(246,248,255)
  local edge=dark and night.edge or C(167,180,220)
  local glassInk=night.blue and C(13,29,55) or dark and C(30,34,54) or C(60,53,101)
  local glassLite=night.blue and C(25,49,84) or dark and C(43,47,69) or C(77,69,129)
  local pale=dark and night.soft or C(212,216,250)
  local snow=dark and night.frost or C(254,249,254)
  local lit=dark and night.gold or C(255,196,212)
  local gold=dark and night.gold or C(255,224,166)

  local function label(s,x,cy,span,color,align,tight)
    local glyphs={}
    local size=0
    local needed=0
    for i=1,#s do
      local g=face[s:sub(i,i)] or lower[s:sub(i,i)]
      if not g then return false end
      glyphs[i]=g
      size=size+g.w
      if g.w>=6 then needed=needed+1 end
    end
    local room=math.floor(span)
    local gaps=#s-1
    local gap=(tight or not wide or s:find("dB")) and 1 or 2
    if size+gaps*gap>room-2 then gap=1 end
    local trim=(size+gaps>room and needed>0) and math.ceil((size+gaps-room)/needed) or 0
    if trim>1 then return false end
    local width=size-trim*needed+gap*gaps
    if width>room then return false end
    local left=floor(x+(room-width)*(align or .5)+.5)

    local top=floor(cy)-(wide and 5 or 4)
    for _,g in ipairs(glyphs) do
      local dw=g.w>=6 and g.w-trim or g.w
      for _,run in ipairs(g.runs) do
        local a,b=floor(run[1]*dw/g.w+.5),floor((run[1]+run[3])*dw/g.w+.5)
        if b-a==2 and g.w>=5 then
          local outer=a==0 and a or b-1
          local inner=a==0 and a+1 or b-2
          rect(left+outer,top+run[2],1,1,color)
          rect(left+inner,top+run[2],1,1,color,(a==0 or b==dw) and .63 or .73)
        else
          rect(left+a,top+run[2],max(1,b-a),1,color)
        end
      end
      left=left+dw+gap
    end
    return true
  end
  local function text(s,x,cy,span,size,color,align)
    if size==11 and label(s,x,cy,span,color,align) then return end
    if not self.legend(s,x,cy,span,size+5,size,color,align or .5,size>=11 and size<=12) then
      px(fit_px(s,span,1),x,cy-3,1,color)
    end
  end
  local function box(x,yy,bw,bh,out,inside)
    rect(x+2,yy,bw-4,bh,out)
    rect(x,yy+2,bw,bh-4,out)
    rect(x+1,yy+1,bw-2,bh-2,inside)
  end

  local function hot(b)
    return self.parts[self.hover]==b and not work.mixCapture and not work.cargo
  end
  local function key(b,fill,border,off)
    local lit=not off and hot(b)
    local tint=fill or (dark and night.key or CREAM_L)
    if lit then tint=mix(tint,WHITE,.1) end
    draw_keycap(b[5],b[6],b[7],b[8],tint,lit and (dark and night.gold or PINK_D) or border or edge,
      night.blue and C(110,148,189) or dark and C(126,131,152) or WHITE,dark and night.shade or mix(edge,tint,.45),lit and a.down,lit,.38)
  end
  local function chip(s,b,fill,ink,off)
    key(b,fill,nil,off)
    local dy=hot(b) and a.down and not off and 1 or 0
    text(s,b[5]+2,b[6]+b[8]//2+dy,b[7]-4,11,off and dim or ink or col)
  end
  rect(0,y,w,h,base)
  -- Shared LCD. Only the original art is scaled, uniformly.
  box(x,top,full,D-3,edge,glassInk)
  for j=0,D-6,3 do rect(x+2,top+1+j,full-4,1,glassLite,.28) end

  if dark and not night.alt then night:portrait(ax,top+1,aw,ah)
  else
    local sw=floor(82*aw/ah+.5)
    blit(BACKDROPS[scene_idx].slot,501-sw//2,33,sw,82,ax,top+1,aw,ah)
    local fade=aw//5
    for i=0,fade do
      rect(ax+i,top+1,1,ah,glassInk,1-i/fade)
      rect(ax+aw-i-1,top+1,1,ah,glassInk,1-i/fade)
    end
  end
  local cy=top+ah//2
  local band=top+ah//5

  local stamp=fmt_time(st.pos)
  local unit=wide and ah>=59 and 3 or 2
  if px_w(stamp,unit)<=lw+4 then
    px_sh(stamp,l,cy-(7*unit)//2,unit,snow,1,2,C(13,11,30),.65)
  else text(stamp,l,cy,lw+2,wide and 21 or 16,snow,0) end
  local led=st.recing and PINK or st.active and MINT or lit
  rect(l,band-2,5,5,led)
  -- The portrait LCD replaces the wings. Keep their range, return and
  -- action previews on the same physical hint line as recording notices.
  local hint=(a.hint and a.hint~="" and a.hint) or st.cue or st.repeatLabel
  if hint and hint~="" then
    if self.legends then
      self.legends[#self.legends+1]={hint,l+10,band,lw-10,10,9,lit,0}
    else text(fit_px(hint,lw-10,1),l+10,band,lw-10,9,lit,0) end
  else
    text("TIME",l+10,band,31,9,snow,0)
    text(fmt_srate(st.srate),l+45,band,lw-45,9,pale,1)
  end
  local bs=string.format("%03d.%d",st.disp_bar,st.disp_beat)

  box(l+lw-bsW,by-8,bsW,17,glassLite,mix(glassLite,glassInk,.24))
  text(bs,l+lw-bsW+2,by,bsW-4,11,work.wingHot and MINT or snow)
  local name=st.recing and "REC" or st.active and "PLAYING" or st.paused and "PAUSED" or "STOPPED"
  text(name,l,by,lw-bsW-4,11,st.active and led or pale,0)

  local rx,rw,tx,ty,sigW=a.rx,a.rw,a.tx,a.ty,a.sigW
  local drag,ed=work.dragBpm,work.edit
  local tempo=ed and ed.s or string.format("%.2f",work.preview or drag and (drag.last or drag.original) or st.bpm)
  local bpmW=work.preview and (wide and 49 or 37) or wide and 34 or 27
  local bpmY=top+floor(.295*ah)
  local bpmSz=wide and ah>=59 and 21 or 16
  local tint=ed and ed.bad and CORAL or (ed or drag or work.preview) and MINT or gold
  local tw=rw-bpmW-3
  if ed and ed.select then rect(rx-1,bpmY-bpmSz//2-1,tw+1,bpmSz+3,INDIGO) end
  local function tempoWidth(s)
    local d=min(bpmSz,floor(tw*7/max(1,px_w(tempo))))
    return floor((px_w(s)+1)*d/7+.5)
  end
  text(tempo,rx,bpmY,tw,bpmSz,tint,0)
  if ed and not ed.select then
    rect(rx+(ed.pos>0 and min(tw,tempoWidth(ed.s:sub(1,ed.pos))) or 0),bpmY-bpmSz//2,1,bpmSz,snow)
  elseif not ed and (hot(a.bpm) or drag) and not st.recing then
    local k=tempoWidth(tempo:match("^%d+") or "")+3
    local fine=drag and drag.fine or (not drag and a.mx>=C_BPM.x+41)
    rect(rx+(fine and k or 0),bpmY+bpmSz//2+1,fine and min(tw,tempoWidth(tempo))-k or k-3,1,MINT)
  end
  text(ed and "SET" or work.preview and "APPLY" or "BPM",rx+rw-bpmW,bpmY,bpmW,11,pale,1)
  if wide and rw>=146 and not work.preview then rect(rx+rw-bpmW-6,bpmY-8,1,17,edge) end
  -- One cap, one action. Intact crown and sparkle pixels at either width.
  do
    local b=a.tap
    local bx,by,bw,bh=b[5],b[6],b[7],b[8]
    local down=hot(b) and a.down and not st.recing
    local push=down and 1 or 0
    local fill=work.preview and MINT or dark and night.gold or C(255,234,198)
    local rim=work.preview and TEAL or dark and night.goldLo or C(204,151,115)
    draw_keycap(bx,by,bw,bh,fill,hot(b) and PINK_D or rim,IVORY,rim,down,hot(b),.48)
    if glass.enabled and not down then
      blit(glass.slot,216,100,106,40,bx,by,bw,bh,.48)
      for j=2,bh-4 do
        local run=math.max(1,floor((bh-3-j)*.8))
        rect(bx+2,by+j,run,1,WHITE,.16)
      end
    end
    local cx=bx+(wide and 7 or 4)+push
    local cy=by+bh//2+push
    local inks=night.inkD
    spr("crown",cx,cy-3,1,inks)
    local sx=bx+bw-(wide and 6 or 5)
    rect(sx-1,by+4,3,1,inks,.7)
    rect(sx,by+3,1,3,inks,.7)
    if wide then rect(sx-2,by+4,5,1,inks,.34);rect(sx,by+2,1,5,inks,.34) end
    text("TAP",cx+(wide and 12 or 11),cy,wide and 26 or 20,11,inks)
    if tap_msg and not work.preview then rect(bx+5,by+bh-4,bw-10,1,PINK_D) end
  end
  text(string.format("%d/%d",st.ts_num,st.ts_den),rx,ty,sigW,11,work.meterHot and MINT or snow,0)
  local beatN=clamp(st.ts_num,1,32)
  local step=a.beats[7]/beatN
  local dot=max(1,min(wide and 7 or 6,floor(step)-1))
  for i=0,beatN-1 do
    local u=rx+sigW+floor(i*step+(step-dot)*.5)
    local j=ty-dot//2
    local fill=work.beatIndex==i+1 or st.active and (st.disp_beat-1)%beatN==i
    local c=work.beatIndex==i+1 and MINT or fill and lit or i==0 and PINK or pale
    if dot<5 then rect(u,ty-2,dot,fill and 6 or 4,c)
    else
    for k=0,dot-1 do
      local a=min(k,dot-1-k)
      local dx=a==0 and 2 or a==1 and 1 or 0
      local wid=dot-dx*2
      rect(u+dx,j+k,wid,1,c)
      if a>0 and not fill then rect(u+dx+1,j+k,wid-2,1,glassInk) end
    end

    end
  end
  local sy,start,length=a.sy,a.start,a.length
  local map=work:hasMap()
  if map then sy=sy-3 end
  local pct=clamp(st.pos/max(.001,st.projlen),0,1)
  text("SEEK",x+1,sy,37,10,dim,0)
  rect(start,sy-3,length,7,edge)
  rect(start+1,sy-2,length-2,5,dark and night.shade or C(249,250,255))
  local progress=floor((length-6)*pct)
  rect(start+1,sy-2,progress,5,dark and night.played or PERI)
  rect(start+progress+1,sy-5,4,11,PINK)
  rect(start+progress+1,sy-5,4,1,PINK_LL)
  text(string.format("%d%%",math.floor(100*pct+.5)),right-40,sy,39,10,dim,1)
  -- Home through record use the same glyphs as the standard deck.

  if map then
    local cut=floor(a.S*29/40+.5)
    blit(self.slot,SEEK_X,151,SEEK_W,12,start,a.low+cut,length,a.S-cut)
  end
  local normal=dark and night.key or CREAM_L
  local keys={normal,dark and night.key or C(201,249,235),dark and night.key or C(236,234,254),dark and C(178,176,212) or C(179,179,229),dark and night.key or C(255,229,235)}
  local colors={col,dark and MINT or C(49,124,126),col,C(58,51,84),dark and PINK or C(220,71,114)}
  if st.active or st.paused then
    local idx=st.paused and 3 or st.recing and 5 or 2
    keys[idx]=st.paused and PERI or st.recing and PINK or MINT
    colors[idx]=DEEP
    keys[4]=dark and night.key or C(234,234,254)
    colors[4]=col
  end

  for i=1,5 do
    local b=a.keys[i]
    key(b,keys[i])
    local cx,cy=b[5]+b[7]//2,b[6]+b[8]//2
    local ink=colors[i]
    if i==1 then rect(cx-8,cy-6,3,12,ink);px("\6",cx-4,cy-6,2,ink)
    elseif i==2 then px("\6",cx-5,cy-6,2,ink)
    elseif i==3 then rect(cx-6,cy-6,4,12,ink);rect(cx+2,cy-6,4,12,ink)
    elseif i==4 then rect(cx-5,cy-5,10,10,ink)
    else circle_fill(cx,cy,5,ink);rect(cx-2,cy-2,2,2,WHITE,.35) end
  end

  for i,p in ipairs(CPIL) do
    local on=i==1 and a.loop or i==2 and a.click or i==4 and a.dirty
    local fill=on and (i==1 and gold or i==2 and MINT or PINK)
    chip(p.label,a.keys[i+5],fill,on and DEEP,i==3 and a.noUndo)
  end
  local row,th,space,from,channelW,meterW=a.row,a.th,a.space,a.from,a.channelW,a.meterW
  box(x,row,meterW,space,edge,glassInk)
  box(from,row,channelW,space,edge,bed)
  for i,b in ipairs(a.tabs) do
    local cap=a.caps[i]
    if cap then
      local sel=cap.id==work.page
      local left,bw=b[5],b[7]
      local bg=sel and (dark and night.selected[1] or PINK) or glassLite
      rect(left,row+2,bw,th-2,hot(b) and mix(bg,WHITE,.14) or bg)
      if sel then rect(left,row+th-1,bw,2,dark and night.gold or PINK_D) end
      text(cap.s,left+1,row+1+th//2,bw-2,11,sel and (dark and night.warm or DEEP) or snow)
      if cap.id=="VU" and (clipL or clipR) then rect(left+bw-3,row+2,3,3,CORAL) end
    end
  end
  blit(self.slot,table.unpack(a.live))
  local chanLeft,chanRight,chanW,height,head=a.chanLeft,a.chanRight,a.chanW,a.height,a.head
  local pinX,colorX=a.pinX,a.colorX
  chip("<",a.prev)
  chip(work.lock and "LOCK" or "PIN",a.pin,work.lock and gold,work.lock and DEEP,not tr and not work.lock)
  chip(">",a.next)
  rect(colorX,head+4,5,height-8,a.tcol)
  local function trackText(str,xx,yy,span)
    GFX.setfont(15,"Microsoft YaHei UI",wide and 13 or 12,0)
    local chars,tw={},0
    for _,u in utf8.codes(str) do
      local ch=utf8.char(u)
      local g=face[ch] or lower[ch]
      local amount,ht=GFX.measurestr(ch)
      if g then amount=g.w end
      local pad=(#chars>0 and 1 or 0)
      if span<70 and (ch==" " or (chars[#chars] and not chars[#chars].g)) then pad=0 end
      local advance=amount+pad
      if tw+advance>span then
        while tw+9>span and #chars>0 do tw=tw-table.remove(chars).step end
        chars[#chars+1]={s="...",w=8,g=true,pad=1}
        break
      end
      chars[#chars+1]={s=ch,w=amount,h=ht,g=g,step=advance,pad=pad}
      tw=tw+advance
    end
    for _,e in ipairs(chars) do
      xx=xx+e.pad
      if e.g then label(e.s,xx,yy,e.w,col,0,true)
      else
        GFX.x,GFX.y=xx,yy-e.h//2
        GFX.set(col[1],col[2],col[3],1);GFX.drawstr(e.s)
      end
      xx=xx+e.w
    end
  end
  trackText(a.name,colorX+8,head+height//2,pinX-colorX-10)

  local line2,bw=a.line2,a.bw
  if not tr then
    text(work.lock and "PIN MISSING" or "SELECT A TRACK",chanLeft,line2+height,chanW,11,dim)
    return
  end
  chip("R",a.strip[1],a.arm and PINK,a.arm and DEEP)
  chip("M",a.strip[2],a.mute and INDIGO,a.mute and WHITE)
  chip("S",a.strip[3],a.solo and gold,a.solo and DEEP)
  chip(a.fx==0 and "FX+" or a.fx>99 and "99+" or "FX"..a.fx,a.strip[4],a.fx>0 and (night.blue and C(44,65,107) or dark and C(69,63,91) or PERI))
  if work.mixDrag then
    local g=work.mixDrag
    local value=g.key=="D_VOL" and work.mixDb(g.value,g.fine).." dB" or work.mixPan(g.value)
    text(value,a.strip[5][5],line2+height//2,chanRight-a.strip[5][5],11,col,1)
  else
    chip("ENV",a.strip[5],work.touch and MINT,work.touch and DEEP,not reaper.GetTouchedOrFocusedFX)
    text(work.mixDb(a.volValue).." dB",chanLeft+bw,line2+height//2,chanW-bw,11,a.volValue>1.006 and glass.alarmInk or col,1)
  end
  local line3,len=a.line3,a.len
  local t=line3+height//2
  local pos=chanLeft+3+floor((len-6)*fader_vol_to_norm(a.volValue)+.5)
  rect(chanLeft,t-3,len,7,edge)
  rect(chanLeft+1,t-2,len-2,5,dark and night.shade or WHITE)
  rect(chanLeft+1,t-2,pos-chanLeft,5,PINK)
  rect(chanLeft+3+floor((len-6)*fader_vol_to_norm(1)+.5),t-5,1,11,INDIGO_L)
  rect(pos-3,t-6,7,13,hot(a.vol) and CORAL or PINK_D)
  rect(pos-2,t-5,5,11,PINK)
  rect(pos-2,t-5,5,2,PINK_LL)

  chip(a.dual and "DUAL" or work.mixPan(a.panValue),a.pan)
  local nx=a.pan[5]+a.pan[7]+2
  text(a.num:gsub("TR ","#"),nx,t,chanRight-nx,11,dim,1)
end
end
