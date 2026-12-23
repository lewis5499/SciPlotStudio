function sciplot_read_native
% Extract native graphics from a trusted temporary FIG. Never save the FIG.
src=getenv('SCIPLOT_IMPORT_FIG'); dst=getenv('SCIPLOT_IMPORT_JSON');
assert(isfile(src)&&~isempty(dst),'Missing input FIG or output JSON.');
f=openfig(src,'new','invisible'); cleanupFig=onCleanup(@() delete(f)); %#ok<NASGU>
drawnow;
old=f.Units; f.Units='centimeters'; sizeCM=f.Position(3:4); f.Units=old;
scene=struct('version',1,'size_cm',sizeCM,'background',col(f.Color,'#ffffff'), ...
    'axes',{{}},'legends',{{}},'warnings',{{}});
axesHandles=gobjects(0); seriesHandles=gobjects(0); ids={}; warn={}; count=0;
visit(f);
for k=1:numel(axesHandles)
    a=axesHandles(k); polar=strcmp(a.Type,'polaraxes'); aid=sprintf('axes%d',k);
    meta=axisMeta(a,f,aid,polar); ignore=gobjects(0);
    for p={'Title','Subtitle','XLabel','YLabel','ZLabel'}
        if isprop(a,p{1}) && isgraphics(a.(p{1}),'text'), ignore(end+1)=a.(p{1}); end %#ok<AGROW>
    end
    collect(a);
    scene.axes{end+1}=meta;
end
for h=reshape(flipud(findall(f,'Type','legend')),1,[])
    children=prop(h,'PlotChildren',gobjects(0)); labels=labelList(h.String);
    linked={}; names={}; owner='';
    for j=1:numel(children)
        ix=find(seriesHandles==children(j),1);
        if isempty(ix), warn{end+1}=sprintf('Unsupported legend member %d.',j); continue; end %#ok<AGROW>
        linked{end+1}=ids{ix}; %#ok<AGROW>
        if j<=numel(labels), names{end+1}=labels{j}; else, names{end+1}=''; end %#ok<AGROW>
        if isempty(owner), owner=extractBefore(ids{ix},'_s'); end
    end
    lg=struct('labels',{names},'seriesIds',{linked},'axisId',owner,'position',boxpos(h,f), ...
        'location',char(h.Location),'numcolumns',double(h.NumColumns),'visible',on(h.Visible), ...
        'orientation',char(h.Orientation),'box',on(h.Box),'fontsize',double(h.FontSize), ...
        'fontname',char(h.FontName),'color',col(h.Color,'none'),'textcolor',col(h.TextColor,'#000000'));
    scene.legends{end+1}=lg;
    for u=1:numel(scene.axes)
        aa=scene.axes{u};
        for v=1:numel(aa.series)
            j=find(strcmp(linked,aa.series{v}.id),1);
            if ~isempty(j)&&lg.visible, aa.series{v}.showlegend=true; aa.series{v}.legendlabel=names{j}; end
        end
        scene.axes{u}=aa;
    end
end
if ~isempty(scene.legends), scene.legend=scene.legends{1}; end
scene.warnings=unique(warn,'stable');
assert(~isempty(scene.axes),'No supported axes were found in the FIG.');
fid=fopen(dst,'w','n','UTF-8'); assert(fid~=-1,'Cannot create import result.');
cleanupFile=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s',jsonencode(scene,'ConvertInfAndNaN',true));

    function visit(container)
        % Bottom to top, including hidden data handles and nested layouts.
        for obj=reshape(flipud(allchild(container)),1,[])
            typ=lower(obj.Type);
            switch typ
                case {'axes','polaraxes'}
                    axesHandles(end+1)=obj;
                case {'tiledlayout','uipanel','uitab','uitabgroup','uicontainer','uigridlayout'}
                    visit(obj);
                case {'colorbar','geoaxes','geographicaxes','textboxshape','textarrowshape','arrowshape','rectangle','ellipse'}
                    warn{end+1}=sprintf('Unsupported figure object: %s.',typ);
                case 'annotationpane'
                    if ~isempty(allchild(obj)), warn{end+1}='Figure annotations are not converted to data.'; end
            end
        end
    end

    function collect(container)
        for obj=reshape(flipud(allchild(container)),1,[])
            typ=lower(obj.Type);
            if any(ignore==obj), continue; end
            if strcmp(typ,'hggroup'), collect(obj); continue; end
            if strcmp(typ,'text')
                str=multiline(obj.String);
                if ~isempty(str)
                    pos=obj.Position;
                    meta.texts{end+1}=struct('text',str,'x',pos(1),'y',pos(2),'units',char(obj.Units), ...
                        'fontsize',double(obj.FontSize),'fontname',obj.FontName,'fontweight',obj.FontWeight, ...
                        'color',col(obj.Color,'#000000'),'halign',char(obj.HorizontalAlignment), ...
                        'valign',char(obj.VerticalAlignment),'rotation',obj.Rotation,'visible',on(obj.Visible), ...
                        'interpreter',char(obj.Interpreter),'tag',obj.Tag);
                end
                continue
            end
            id=sprintf('%s_s%d',aid,numel(ids)+1);
            [s,msg]=seriesMeta(obj,id,polar,meta);
            if ~isempty(msg), warn{end+1}=msg; end
            if isempty(s), continue; end
            count=count+numel(s.x); assert(count<=1000000,'FIG import exceeds one million points.');
            meta.series{end+1}=s;
            seriesHandles(end+1)=obj; ids{end+1}=id;
        end
    end
end

function [s,msg]=seriesMeta(obj,id,polar,axis)
typ=lower(obj.Type); s=[]; msg='';
switch typ
    case {'line','scatter','stair','patch'}
        if polar && isprop(obj,'ThetaData'), x=obj.ThetaData; y=obj.RData;
        else, x=obj.XData; y=obj.YData; end
        z=prop(obj,'ZData',[]);
        if ~isempty(z)&&(~isvector(z)||any(z(:)~=0)), msg=sprintf('%s: unsupported 3D %s (not flattened).',id,typ); return; end
        kind=typ; if strcmp(typ,'stair'), kind='stairs'; end
    case 'constantline'
        val=obj.Value; direction=char(prop(obj,'InterceptAxis','x'));
        if ~isnumeric(val)||~isscalar(val), msg=[id ': unsupported nonnumeric constant line.']; return; end
        if strcmpi(direction,'x'), x=[val val]; y=axis.ylim; else, x=axis.xlim; y=[val val]; end
        kind='reference';
    case {'light','toolbar','axestoolbar','datatip','contextmenu','uicontextmenu'}
        return
    otherwise
        msg=sprintf('%s: unsupported axes object %s (%s).',id,typ,class(obj)); return
end
if ~isnumeric(x)||~isnumeric(y)||~isreal(x)||~isreal(y)||~isequal(size(x),size(y))
    msg=sprintf('%s: unsupported array for %s.',id,typ); return
end
if ~isvector(x)&&~isempty(x)
    if strcmp(kind,'patch'), x=[x;nan(1,size(x,2))]; y=[y;nan(1,size(y,2))];
    else, msg=sprintf('%s: nonvector %s data not flattened.',id,typ); return; end
end
s=struct('id',id,'kind',kind,'name',multiline(prop(obj,'DisplayName','')), ...
    'visible',on(prop(obj,'Visible','on')),'showlegend',false,'tag',prop(obj,'Tag',''), ...
    'linestyle',char(prop(obj,'LineStyle','none')),'marker',char(prop(obj,'Marker','none')), ...
    'width',double(prop(obj,'LineWidth',0.5)),'markersize',double(prop(obj,'MarkerSize',6)));
s.x=listnum(x); s.y=listnum(y);
c=prop(obj,'Color',[]); cd=prop(obj,'CData',[]);
if isempty(c) && size(cd,2)==3 && ~isempty(cd), c=cd(1,:); end
s.color=col(c,'#212121');
s.markerfacecolor=col(prop(obj,'MarkerFaceColor','none'),'none');
s.markeredgecolor=col(prop(obj,'MarkerEdgeColor','auto'),'auto');
s.facecolor=col(prop(obj,'FaceColor','none'),'none'); s.edgecolor=col(prop(obj,'EdgeColor','none'),'none');
s.facealpha=alphaValue(prop(obj,'FaceAlpha',1)); s.edgealpha=alphaValue(prop(obj,'EdgeAlpha',1));
s.markerfacealpha=alphaValue(prop(obj,'MarkerFaceAlpha',1)); s.markeredgealpha=alphaValue(prop(obj,'MarkerEdgeAlpha',1));
if strcmp(kind,'scatter')
    s.sizedata=listnum(obj.SizeData);
    if ~isempty(obj.SizeData), s.markersize=sqrt(double(obj.SizeData(1))); end
    if size(cd,1)>1 && size(cd,2)==3
        s.pointcolors=reshape(cellstr(compose('#%02x%02x%02x',uint8(255*double(cd)))),1,[]);
    elseif isnumeric(cd)&&~isempty(cd)&&size(cd,2)~=3
        msg=sprintf('%s: scatter colormap-indexed colors not converted.',id);
    end
end
if strcmp(kind,'reference'), s.label=multiline(prop(obj,'Label','')); end
if ~polar && isprop(obj,'YAxisIndex'), s.yaxisindex=double(obj.YAxisIndex); end
end

function m=axisMeta(a,f,id,polar)
m=struct('id',id,'tag',char(a.Tag),'name',char(a.Tag),'title',multiline(a.Title.String), ...
    'kind','cartesian','visible',on(a.Visible),'position',boxpos(a,f),'fontsize',a.FontSize, ...
    'fontname',char(a.FontName),'background',col(prop(a,'Color','none'),'none'), ...
    'width',a.LineWidth,'box',on(prop(a,'Box','off')),'series',{{}},'texts',{{}});
m.titlefontweight=char(a.Title.FontWeight); m.titlefontsize=double(a.Title.FontSize);
m.gridcolor=col(a.GridColor,'#808080'); m.gridalpha=double(a.GridAlpha);
m.gridlinestyle=char(a.GridLineStyle); m.tickdir=char(prop(a,'TickDir','out'));
if polar
    m.kind='polar'; m.rlim=a.RLim; m.rticks=listnum(a.RTick); m.rticklabels=labelList(a.RTickLabel);
    m.thetalim=a.ThetaLim; m.thetaticks=listnum(a.ThetaTick); m.thetaticklabels=labelList(a.ThetaTickLabel);
    m.thetadir=char(a.ThetaDir); m.thetazerolocation=char(a.ThetaZeroLocation); m.raxislocation=a.RAxisLocation;
    m.thetaunits=char(a.ThetaAxisUnits); m.rdir=char(a.RDir); m.grid=[on(a.ThetaGrid),on(a.RGrid)];
    m.xlim=deg2rad(m.thetalim); m.ylim=m.rlim; m.xlabel=''; m.ylabel='';
    if strcmpi(m.thetaunits,'radians')
        m.xlim=m.thetalim; m.thetalim=rad2deg(m.thetalim);
        m.thetaticks=listnum(rad2deg(a.ThetaTick)); m.raxislocation=rad2deg(m.raxislocation);
    end
else
    m.xlabel=multiline(a.XLabel.String); m.ylabel=multiline(a.YLabel.String);
    m.xlim=a.XLim; m.ylim=a.YLim; m.xticks=listnum(a.XTick); m.yticks=listnum(a.YTick);
    m.xticklabels=labelList(a.XTickLabel); m.yticklabels=labelList(a.YTickLabel);
    m.xdir=char(a.XDir); m.ydir=char(a.YDir); m.xscale=char(a.XScale); m.yscale=char(a.YScale);
    m.grid=[on(a.XGrid),on(a.YGrid)]; m.xcolor=col(a.XColor,'#222222'); m.ycolor=col(a.YColor,'#222222');
    m.xaxislocation=char(a.XAxisLocation); m.yaxislocation=char(a.YAxisLocation);
    m.xminortick=on(a.XMinorTick); m.yminortick=on(a.YMinorTick);
    m.xminorgrid=on(a.XMinorGrid); m.yminorgrid=on(a.YMinorGrid);
    m.xlabelsize=double(a.XLabel.FontSize); m.ylabelsize=double(a.YLabel.FontSize);
    m.xrotation=double(a.XTickLabelRotation); m.yrotation=double(a.YTickLabelRotation);
    m.dataaspectratio=a.DataAspectRatio; m.dataaspectratiomode=char(a.DataAspectRatioMode);
    if numel(a.YAxis)>1
        m.y2lim=a.YAxis(2).Limits; m.y2ticks=listnum(a.YAxis(2).TickValues); m.y2ticklabels=labelList(a.YAxis(2).TickLabels);
        m.y2label=multiline(a.YAxis(2).Label.String); m.y2color=col(a.YAxis(2).Color,'#222222');
    end
end
end

function v=prop(o,name,fallback)
if isprop(o,name), v=o.(name); else, v=fallback; end
end
function yes=on(v)
yes=strcmpi(string(v),'on');
end
function s=multiline(v)
s=char(strjoin(string(labelList(v)),newline));
end
function items=labelList(v)
if ischar(v), if size(v,1)>1, items=cellstr(v); else, items={v}; end
else, items=cellstr(string(v(:)))'; end
items=reshape(items,1,[]);
end
function p=boxpos(o,f)
% Figure-relative pixels include nested layout offsets.
try
    xy=getpixelposition(o,true); rect=getpixelposition(f);
    p=[(xy(1)-1)/rect(3),(xy(2)-1)/rect(4),xy(3)/rect(3),xy(4)/rect(4)];
catch
    old=o.Units; o.Units='normalized'; p=o.Position; o.Units=old;
end
end
function s=col(v,fallback)
if isnumeric(v)&&numel(v)==3&&all(isfinite(v(:)))
    rgb=double(v(:)'); if isinteger(v), rgb=rgb/double(intmax(class(v))); end
    s=sprintf('#%02x%02x%02x',uint8(255*max(0,min(1,rgb))));
elseif (ischar(v)||isstring(v))&&strlength(string(v))>0, s=char(v);
else, s=fallback; end
end
function a=alphaValue(v)
if isnumeric(v)&&isscalar(v)&&isfinite(v), a=double(v); else, a=1; end
end
function v=listnum(v)
% One numeric scalar otherwise encodes as a JSON number, not an array.
v=reshape(double(v),1,[]); if numel(v)==1, v={v}; end
end
