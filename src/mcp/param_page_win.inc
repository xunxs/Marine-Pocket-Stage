// A single synchronous scan for the fixed Action. No FX pointer, name or
// search result survives the call. Lua still resolves the instance, checks
// the cursor and reads the actual values and write restrictions on this page.
static bool (*validPageTrack)(void*,void*,const char*);
static int (*paramCount)(void*,int);
static bool (*paramName)(void*,int,int,char*,int);
static bool (*paramIdent)(void*,int,int,char*,int);
static void installParamPage(Host *h){
    validPageTrack=(decltype(validPageTrack))h->get("ValidatePtr2");
    paramCount=(decltype(paramCount))h->get("TrackFX_GetNumParams");
    paramName=(decltype(paramName))h->get("TrackFX_GetParamName");
    paramIdent=(decltype(paramIdent))h->get("TrackFX_GetParamIdent");
}

// Match read.lua's fold byte for byte, including the separator and overflow.
static void foldField(uint64_t &hash,std::string_view field){
    for(unsigned char c:field)hash=hash*33+c;
    hash=hash*33+255;
}
static int paramPage(void *track,int fx,int count,int offset,int limit,const char *term,
                     const char *seed,char *out,int size){
    if(GetCurrentThreadId()!=uiThread || !active || !taken || !current() || !actionReply.empty()
       || !validPageTrack || !paramCount || !paramName || !paramIdent
       || !track || !validPageTrack(bound,track,"MediaTrack*") || fx<0 || count<0
       || offset<0 || offset>count || limit<1 || limit>64 || !term || !seed || !out
       || size<17+limit*11 || std::strlen(seed)!=16 || paramCount(track,fx)!=count)return -1;
    uint64_t hash=0;
    auto parsed=std::from_chars(seed,seed+16,hash,16);
    if(parsed.ec!=std::errc{} || parsed.ptr!=seed+16)return -1;
    const std::string_view search(term);
    auto equal=[](unsigned char c,unsigned char query){
        return (c>='A' && c<='Z' ? c+32 : c)==query;
    };
    int total=0;
    // 16 hex digits followed by up to 64 space-delimited int indices.
    char indices[64*11];
    char *next=indices;
    constexpr int capacity=4096;
    char text[capacity+1];
    text[capacity]=0;
    for(int k=0;k<count;++k){
        text[0]=0;
        if(!paramName(track,fx,k,text,capacity))return -1;
        std::string_view name(text);
        // Leave possible redactions and truncated strings to the original
        // Lua reader. No raw label crosses this interface.
        if(name.size()>=capacity-1 || name.substr(0,1)=="/" || name.substr(0,2)=="\\\\"
           || name.find(":/")!=name.npos || name.find(":\\")!=name.npos)return -1;
        if(!search.empty() && std::search(name.begin(),name.end(),search.begin(),search.end(),equal)==name.end())continue;
        char digits[12];
        auto end=std::to_chars(digits,digits+sizeof(digits),k).ptr;
        if(total>=offset && total-offset<limit){
            *next++=' ';
            next=std::copy(digits,end,next);
        }
        ++total;
        foldField(hash,{digits,size_t(end-digits)});
        foldField(hash,name);
        text[0]=0;
        if(!paramIdent(track,fx,k,text,capacity))text[0]=0;
        std::string_view id(text);
        if(id.size()>=capacity-1)return -1;
        foldField(hash,id);
    }
    std::snprintf(out,17,"%016llx",static_cast<unsigned long long>(hash));
    *std::copy(indices,next,out+16)=0;
    return total;
}
static void *paramPageArgs(void **a,int n){
    if(n!=9)return (void*)INT_PTR(-1);
    return (void*)INT_PTR(paramPage(a[0],int(INT_PTR(a[1])),int(INT_PTR(a[2])),int(INT_PTR(a[3])),
        int(INT_PTR(a[4])),(const char*)a[5],(const char*)a[6],(char*)a[7],int(INT_PTR(a[8]))));
}
static char paramPageDef[]="int\0MediaTrack*,int,int,int,int,const char*,const char*,char*,int\0"
    "track,fx,count,offset,limit,term,seed,bufOut,bufOut_sz\0Scan FX identities for the active MARINE Action.\0";
