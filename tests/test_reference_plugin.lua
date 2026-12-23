local root=arg[1]
local function mkdir(p) local ok=lfs.mkdir(p); if not ok and not lfs.attributes(p) then error("mkdir failed") end end
local function read(p) local f=assert(io.open(p,"rb"));local s=f:read("*all");f:close();return s end
local function exists(p) return lfs.attributes(p,"mode") end
local function child(a,b) return a.."/"..b end
_PLUGIN={path=root.."/GangnamSnap.lrplugin"}
local function photo(id)
    local p={localIdentifier=id, settings={Temperature=5000,Tint=0,Exposure2012=0,Highlights2012=0,Shadows2012=0,WhiteBalance="Custom",AutoLateralCA=id==1 and 1 or 0,LensProfileEnable=id==1 and 1 or 0,LuminanceSmoothing=id==1 and 30 or 0,ColorNoiseReduction=25},snaps={}}
    function p:getRawMetadata(k)
        if k=="fileFormat" then return "RAW" end
        if k=="path" then return "C:/test/"..id..".ARW" end
        if k=="isVirtualCopy" then return false end
    end
    function p:getDevelopSettings() local out={} for k,v in pairs(self.settings) do out[k]=v end return out end
    function p:createDevelopSnapshot(name) self.snaps[name]=self:getDevelopSettings(); return true end
    function p:applyDevelopSettings(edits) for k,v in pairs(edits) do self.settings[k]=v end end
    return p
end
local refs={photo(1),photo(2),photo(3)}
local cat={selection=refs}
function cat:getTargetPhoto() return self.selection[1] end
function cat:getTargetPhotos() return self.selection end
function cat:getPath() return "test.lrcat" end
function cat:withWriteAccessDo(title,fn) fn() end
local calls=0
local sdk={
 LrApplication={activeCatalog=function() return cat end},
 LrDialogs={message=function(title,text,mode) print(text);assert(mode=="info") end},
 LrTasks={pcall=pcall,startAsyncTask=function(fn)fn()end,sleep=function(n) os.execute("sleep 0.04")end},
 LrFileUtils={exists=exists,readFile=read,createDirectory=mkdir},
 LrPathUtils={child=child,parent=function(p)return root end},
 LrDate={currentTime=os.time},
 LrExportSession=function(args)
    local p=args.photosToExport[1]
    local out=args.exportSettings.LR_export_destinationPathPrefix.."/frame.jpg"
    local source=(p==refs[1] or p.settings.Exposure2012>0) and "light" or "dark"
    local f=assert(io.open(out,"wb"));f:write(read(root.."/"..source..".jpg"));f:close()
    calls=calls+1
    return {renditions=function() return ipairs({{waitForRender=function() return true,out end}})end}
 end
}
function import(name) return assert(sdk[name]) end
dofile("GangnamSnap.lrplugin/Match.lua")
assert(calls==5)
assert(refs[1].settings.Exposure2012==0 and next(refs[1].snaps)==nil)
for i=2,3 do
 local p=refs[i]
 local _,s=next(p.snaps)
 assert(s and s.Exposure2012==0 and s.LuminanceSmoothing==0 and s.AutoLateralCA==0)
 assert(p.settings.Exposure2012>0 and p.settings.AutoLateralCA==1 and p.settings.LensProfileEnable==1 and p.settings.LuminanceSmoothing==30)
end
