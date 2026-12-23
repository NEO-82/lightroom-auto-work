local App = import "LrApplication"
local Dialog = import "LrDialogs"
local Task = import "LrTasks"
local File = import "LrFileUtils"
local Path = import "LrPathUtils"
local Export = import "LrExportSession"
local Date = import "LrDate"
local child = Path.child
local title = "강남스냅 기준 사진 보정"
local root = child(Path.parent(_PLUGIN.path), "ReferenceWork")
local pointer = child(root,"active.txt")
local function read(p)
    if File.exists(p) then return File.readFile(p) end
end
local function round(x) return math.floor(x+.5) end
local keys = {"Temperature","Tint","Highlights2012","Shadows2012","Exposure2012"}
local function values(p)
    local d = p:getDevelopSettings()
    assert(type(d.Highlights2012)=="number" and type(d.Shadows2012)=="number"
        and type(d.Exposure2012)=="number", "현재 처리 버전의 기본 보정값을 읽을 수 없습니다.")
    local temp = tonumber(d.Temperature) or 0
    if temp < 2000 or not tonumber(d.Tint) then temp = 0 end
    return {round(temp),round(tonumber(d.Tint) or 0),round(d.Highlights2012),
            round(d.Shadows2012),round(d.Exposure2012*100)}, d.WhiteBalance
end
local opticalKeys = {"AutoLateralCA", "LensProfileEnable"}
local noiseKeys = {"LuminanceSmoothing", "LuminanceNoiseReductionDetail",
    "LuminanceNoiseReductionContrast", "ColorNoiseReduction",
    "ColorNoiseReductionDetail", "ColorNoiseReductionSmoothness"}
local function copyAvailable(ref, optics, noise)
    local settings = ref:getDevelopSettings()
    local result, missing = {}, {}
    local function copy(keys)
        for _,k in ipairs(keys) do
            local v = settings[k]
            if type(v)=="number" or type(v)=="boolean" then
                result[k]=v
            else
                missing[#missing+1]=k
            end
        end
    end
    if optics then copy(opticalKeys) end
    if noise then copy(noiseKeys) end
    return result, missing
end
local function same(list, wanted)
    if #list ~= #wanted then return false end
    local ids = {}
    for _,p in ipairs(wanted) do ids[p.localIdentifier]=true end
    for _,p in ipairs(list) do if not ids[p.localIdentifier] then return false end end
    return true
end
local function render(photo,folder)
    File.createDirectory(folder)
    local session = Export {
        photosToExport = {photo},
        exportSettings = {
            LR_export_destinationType="specificFolder", LR_export_destinationPathPrefix=folder,
            LR_export_useSubfolder=false, LR_export_postProcessing="doNothing",
            LR_reimportExportedPhoto=false, LR_renamingTokensOn=false,
            LR_format="JPEG", LR_jpeg_quality=.90, LR_export_colorSpace="sRGB",
            LR_size_doConstrain=true, LR_size_resizeType="longEdge", LR_size_maxWidth=1200,
            LR_size_maxHeight=1200, LR_size_units="pixels", LR_size_doNotEnlarge=true,
            LR_collisionHandling="rename", LR_useWatermark=false, LR_outputSharpeningOn=false,
            LR_minimizeEmbeddedMetadata=true, LR_removeLocationMetadata=true,
            LR_removeFaceMetadata=true,
        }
    }
    for _,rendition in session:renditions() do
        local ok, result = rendition:waitForRender()
        assert(ok, tostring(result))
        assert(File.exists(result), "미리보기 생성 실패")
        return
    end
    error("Lightroom에서 미리보기를 내보낼 수 없습니다.")
end

Task.startAsyncTask(function()
    local work, owns, completed = nil, false, 0
    local function at(n) return child(work,n) end
    local ok,err = Task.pcall(function()
        local token = read(pointer)
        assert(token and #token==32 and token:match("^%x+$"),
            "강남스냅 앱에서 ‘Lightroom 연결 대기’를 먼저 누르세요.")
        work = child(root,token)
        assert(File.exists(work) and not File.exists(at("busy")), "이미 사용 중인 연결입니다. 앱에서 다시 시작하세요.")
        local cat = App.activeCatalog()
        local ref = cat:getTargetPhoto()
        assert(ref, "기준 사진을 먼저 선택하세요.")
        local all = cat:getTargetPhotos()
        assert(#all>=2 and #all<=31, "기준 1장과 작업할 사진 1~30장만 선택하세요.")
        local targets = {}
        for _,p in ipairs(all) do
            assert(p:getRawMetadata("fileFormat")~="VIDEO", "동영상은 제외하세요.")
            if p.localIdentifier ~= ref.localIdentifier then
                assert(not p:getRawMetadata("isVirtualCopy"), "작업 대상은 원본 사진을 선택하세요.")
                table.insert(targets,p)
            end
        end
        assert(#targets==#all-1, "기준 사진 선택을 다시 확인하세요.")
        File.createDirectory(at("busy"))
        assert(File.exists(at("busy")), "연결을 시작할 수 없습니다.")
        owns=true
        local last,seen=nil,Date.currentTime()
        local function check()
            assert(read(pointer)==token and not File.exists(at("stop")), "사용자가 작업을 중단했습니다.")
            assert(App.activeCatalog():getPath()==cat:getPath(), "카탈로그가 변경되었습니다.")
            local beat=read(at("alive.txt"))
            if beat and beat~=last then last=beat; seen=Date.currentTime() end
            assert(Date.currentTime()-seen<25, "강남스냅 앱 응답이 중단되었습니다.")
        end
        local function wait(key)
            local elapsed=0
            while true do
                check()
                if not File.exists(at("pause")) then
                    if not key then return end
                    local data=read(at(key))
                    if data then return data end
                    elapsed=elapsed+1
                    assert(elapsed<1800, "앱 응답 대기 시간이 초과됐습니다.")
                end
                Task.sleep(.2)
            end
        end
        wait()
        File.createDirectory(at("count_"..#targets))
        render(ref,at("ref"))
        File.createDirectory(at("reference_ready"))
        assert(wait("accept.txt")=="yes", "기준 사진 승인 오류")
        assert(same(cat:getTargetPhotos(),all) and cat:getTargetPhoto().localIdentifier==ref.localIdentifier,
            "선택한 사진이 바뀌었습니다. 다시 시도하세요.")
        local optics = File.exists(at("copy_optics"))
        local noise = File.exists(at("copy_noise"))
        local shared, missing = copyAvailable(ref, optics, noise)
        if #missing>0 then File.createDirectory(at("settings_incomplete")) end
        for i,p in ipairs(targets) do
            wait()
            assert(not p:getRawMetadata("isVirtualCopy"), "선택한 원본 사진이 변경되었습니다.")
            local snapshot = "강남스냅 보정 전 · "..token:sub(1,8).." · "..i
            cat:withWriteAccessDo(title,function()
                check()
                assert(not File.exists(at("pause")), "적용 중지")
                assert(p:createDevelopSnapshot(snapshot,false), "보정 전 스냅샷 생성 실패")
                if next(shared) then p:applyDevelopSettings(shared, title.." 기본 설정") end
            end)
            Task.sleep(.25)
            wait()
            local afterShared = p:getDevelopSettings()
            for key,value in pairs(shared) do
                if afterShared[key] ~= value then
                    File.createDirectory(at("settings_incomplete"))
                    break
                end
            end
            local base,originalWB = values(p)
            local src = p:getRawMetadata("path")
            -- Optional model hint; proofs and adjustments work without Lua file I/O.
            if src and io and io.open then
                local f = io.open(at("source"..i..".txt"),"wb")
                if f then f:write(src); f:close() end
            end
            for step=0,2 do
                wait()
                local before,wb = values(p)
                local tag = table.concat(before,"_")
                render(p,at("p"..i.."_"..step))
                File.createDirectory(at("ready_"..i.."_".. #targets.."_"..step.."_"..tag))
                local reply=wait("reply"..i.."_"..step..".txt")
                local op,a,b,c,d,e=reply:match("^(%a+) (%-?%d+) (%-?%d+) (%-?%d+) (%-?%d+) (%-?%d+)$")
                assert(op=="finish" or (op=="apply" and step<2), "잘못된 보정 응답")
                local nextValues={tonumber(a),tonumber(b),tonumber(c),tonumber(d),tonumber(e)}
                local bounds={500,9,20,20,30}
                local edits={}
                for j,key in ipairs(keys) do
                    local v=nextValues[j]
                    assert(math.abs(v-base[j])<=bounds[j], "안전 조정 범위 초과")
                    if v~=before[j] then edits[key]=(j==5 and v/100 or v) end
                end
                if edits.Temperature or edits.Tint then
                    assert(base[1]>=2000 and nextValues[1]>=2000, "색온도 정보 부족")
                    edits.WhiteBalance="Custom"
                    edits.Temperature=nextValues[1]
                    edits.Tint=nextValues[2]
                    if op=="finish" and nextValues[1]==base[1] and nextValues[2]==base[2]
                        and originalWB and originalWB~="Custom" then
                        edits.Temperature=nil; edits.Tint=nil; edits.WhiteBalance=originalWB
                    end
                end
                wait()
                if next(edits) then
                    local now,mode=values(p)
                    assert(table.concat(now,"_")==tag and mode==wb, "작업 중 사진을 수정했습니다. 확인 후 다시 시작하세요.")
                    cat:withWriteAccessDo(title,function()
                        check()
                        assert(not File.exists(at("pause")) and not p:getRawMetadata("isVirtualCopy"), "적용 중지")
                        p:applyDevelopSettings(edits,title)
                    end)
                    Task.sleep(.25)
                end
                if op=="finish" then break end
            end
            completed=completed+1
            File.createDirectory(at("done_"..completed))
        end
        File.createDirectory(at("success"))
    end)
    if owns and File.exists(work) then File.createDirectory(at("end")) end
    if ok then
        Dialog.message(title, "선택한 사진 "..completed.."장 처리 완료. Lightroom에서 결과를 검토하세요.", "info")
    else
        Dialog.message(title,tostring(err).."\n완료 "..completed.."장 · 변경된 사진과 보정 전 스냅샷은 유지됩니다.","warning")
    end
end)
