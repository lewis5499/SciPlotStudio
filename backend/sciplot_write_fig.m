function sciplot_write_fig(work)
% Materialize the shared chart geometry as native, editable MATLAB objects.
p = jsondecode(fileread(fullfile(work,'scene.json'), Encoding='UTF-8'));
fid = fopen(fullfile(work,'arrays.bin'),'rb','ieee-le');
assert(fid >= 0,'Could not open the numeric scene.');
cleanupFile = onCleanup(@() fclose(fid)); %#ok<NASGU>
f = figure('Visible','off','Name',p.name,'NumberTitle','off','Color','w', ...
    'Units','centimeters','Position',[2 2 p.width p.height], 'PaperPositionMode','auto');
cleanupFigure = onCleanup(@() close(f)); %#ok<NASGU>
if p.radar
    ax = polaraxes(f);
else
    ax = axes(f);
end
hold(ax,'on')
set(ax,'FontName',p.font,'FontSize',p.fontSize,'LineWidth',p.axesWidth);
if ~p.radar, box(ax,'on'); ax.TickDir = p.tickDir; end
bottom=ax;
if p.top
    bottom.Tag='SciPlotBottomX';
    bottom.Box='off';
    bottom.Units='normalized'; bottom.PositionConstraint='innerposition';
    bottom.Position=p.axesPosition(:)';
    upper=axes(f,'Units','normalized','PositionConstraint','innerposition', ...
        'Position',bottom.Position,'XAxisLocation','top','Color','none', ...
        'Tag','SciPlotTopX','FontName',p.font,'FontSize',p.fontSize, ...
        'LineWidth',p.axesWidth,'TickDir',p.tickDir,'Box','off');
    hold(upper,'on');
    upper.YAxis.Visible='off';
    upper.TickLabelInterpreter='none';
end
objects = gobjects(numel(p.objects),1);
for i=1:numel(p.objects)
    o=item(p.objects,i);
    if p.top
        if o.side==2, ax=upper; else, ax=bottom; end
    end
    if p.right
        if o.side == 1, yyaxis(ax,'left'); else, yyaxis(ax,'right'); end
        hold(ax,'on')
    end
    switch o.type
        case 'line'
            x=arr(fid,o.x); y=arr(fid,o.y);
            if p.radar, h=polarplot(ax,x,y);
            elseif p.dim3, h=plot3(ax,x,y,arr(fid,o.z));
            else
                % plot([],[]) returns zero handles in MATLAB, but an empty
                % Matplotlib line can be a meaningful boxplot flier series.
                h=line('Parent',ax,'XData',x(:)','YData',y(:)');
            end
            set(h,'Color',o.color,'LineWidth',o.width, ...
                'LineStyle',ls(o.lineStyle),'Marker',mk(o.marker),'MarkerSize',o.markerSize);
        case 'scatter'
            x=arr(fid,o.x); y=arr(fid,o.y);
            if p.radar, h=polarscatter(ax,x,y,o.markerSize^2,'Marker',mk(o.marker));
            elseif p.dim3, h=scatter3(ax,x,y,arr(fid,o.z),o.markerSize^2,'Marker',mk(o.marker));
            else, h=scatter(ax,x,y,o.markerSize^2,'Marker',mk(o.marker)); end
            set(h,'MarkerEdgeColor',o.color,'MarkerFaceColor',o.color,'LineWidth',o.width);
        case 'bars'
            edges=arr(fid,o.edges); heights=arr(fid,o.heights);
            h=histogram(ax,'BinEdges',edges(:)','BinCounts',heights(:)', ...
                'FaceColor',o.color,'EdgeColor',o.color,'FaceAlpha',o.alpha,'LineWidth',max(.01,o.width));
        case 'patch'
            h=patch(ax,'XData',arr(fid,o.x),'YData',arr(fid,o.y), ...
                'FaceColor',o.color,'EdgeColor',o.edge,'LineWidth',o.width);
        case {'heatmap','surface3d'}
            x=arr(fid,o.x); y=arr(fid,o.y); z=arr(fid,o.z);
            if strcmp(o.type,'heatmap')
                c=z([1:end,end],[1:end,end]);
                [xx,yy]=meshgrid(x,y);
                h=surface(ax,xx,yy,zeros(size(c)),c,'EdgeColor','none','FaceColor','flat', ...
                    'AlphaData',double(isfinite(c)),'AlphaDataMapping','none','FaceAlpha','flat');
                ax.Color=o.missingColor;
                view(ax,2);
            else
                h=surf(ax,x(:)',y(:),z,'EdgeColor','none');
            end
            colormap(ax,arr(fid,o.map));
            if diff(o.colorLimits)>0, clim(ax,o.colorLimits(:)'); end
            if o.colorbar
                cb=colorbar(ax);
                cb.Label.String=o.colorLabel; cb.Label.Interpreter=o.colorInterpreter;
                cb.FontName=p.font; cb.FontSize=p.fontSize;
            end
        otherwise
            error('SciPlot:UnknownObject','Unknown FIG geometry %s',o.type);
    end
    h.Tag = ['SciPlot:' o.type];
    objects(i)=h;
end
allNames=cellstr(string(p.allLegendNames));
for k=1:numel(p.allLegendIds), objects(p.allLegendIds(k)).DisplayName=allNames{k}; end
ax=bottom;
if isfield(p.x,'color') || isfield(p.y,'color') || ...
        (p.right && isfield(p.y2,'color')) || (p.top && isfield(p.x2,'color'))
    % In automatic mode MATLAB can inherit grid colors from manual rulers.
    % Preserve this figure's native grid color, not the new axis color.
    ax.GridColor=ax.GridColor; ax.MinorGridColor=ax.MinorGridColor;
end
if p.radar
    if isfield(p.x,'color'), ax.ThetaColor=p.x.color; end
    if isfield(p.y,'color'), ax.RColor=p.y.color; end
    if ~isempty(p.x.ticks)
        ax.ThetaTick=rad2deg(p.x.ticks(:)');
        ax.ThetaTickLabel=p.x.labels;
    end
    ax.RLim=p.y.limits(:)';
    if ~isempty(p.y.ticks)
        ax.RTick=p.y.ticks(:)'; ax.RTickLabel=p.y.labels;
    end
    if p.y.reverse, ax.RDir='reverse'; end
else
    if p.right, yyaxis(ax,'left'); end
    axisConfig(ax,'X',p.x);
    axisConfig(ax,'Y',p.y);
    if p.right
        yyaxis(ax,'right'); axisConfig(ax,'Y',p.y2);
        yyaxis(ax,'left');
    end
    if p.top
        axisConfig(upper,'X',p.x2); axisConfig(upper,'Y',p.y);
        upper.YAxis.Visible='off';
        upper.YLabel.String='';
        upper.XGrid='off'; upper.YGrid='off';
        linkaxes([bottom,upper],'y');
        % Keep the axes superposed when editing figure size, axes geometry
        % or Y direction/scale later. Preserve the link with the native figure.
        layoutLink=linkprop([bottom,upper],{'Position','YDir','YScale'});
        setappdata(f,'SciPlotSharedYAxisLayout',layoutLink);
    end
    if p.dim3
        axisConfig(ax,'Z',p.z); view(ax,p.view(1),p.view(2));
    end
    if p.minorGrid
        ax.XMinorGrid='on'; ax.YMinorGrid='on';
        if p.dim3, ax.ZMinorGrid='on'; end
    end
end
t=title(ax,p.title,'Interpreter',p.titleInterpreter);
if p.top && ~isempty(p.title)
    t.Units='normalized'; t.Position=[p.titlePos(:)' 0];
end
ax.TickLabelInterpreter='none';
if p.majorGrid, grid(ax,'on'); else, grid(ax,'off'); end
if p.legend && ~isempty(p.legendIds)
    names=cellstr(string(p.legendNames));
    % Only the explicit handle subset enters the legend. All plotted data,
    % object display names and MATLAB editing handles remain intact.
    lg=legend(ax,objects(p.legendIds),names,'Location','best','Interpreter','none','Box','off');
    lg.FontName=p.font; lg.FontSize=max(3,p.fontSize-.5); lg.AutoUpdate='off';
else
    legend(ax,'off');
end
drawnow;
% Persist Visible=on, so an ordinary double-click opens a visible figure.
f.Visible='on';
savefig(f,fullfile(work,'result.fig'));
% The FIG remains a standard MATLAB file. Also include plain arrays for
% safe data-only reimport of ordinary 2D line/scatter plots without MATLAB.
if any(strcmp(p.kind,{'line','curve','log','scatter'}))
    sciplot_series_v1 = repmat(struct('kind','','name','','x',[],'y',[]),numel(objects),1);
    for k=1:numel(objects)
        o=item(p.objects,k);
        name=objects(k).DisplayName;
        if isempty(name), name=sprintf('Series %d',k); end
        sciplot_series_v1(k)=struct('kind',o.type,'name',name, ...
            'x',double(objects(k).XData(:)), 'y',double(objects(k).YData(:)));
    end
    save(fullfile(work,'result.fig'),'sciplot_series_v1','-append');
end
check=openfig(fullfile(work,'result.fig'),'new','invisible');
cleanupCheck=onCleanup(@() close(check)); %#ok<NASGU>
found=findall(check,'-regexp','Tag','^SciPlot:');
assert(numel(found)==numel(objects),'Native round-trip lost some plot objects.');
end

function axisConfig(ax, letter, spec)
ax.([letter 'Scale'])=spec.scale;
ax.([letter 'Lim'])=spec.limits(:)';
if spec.reverse, ax.([letter 'Dir'])='reverse'; else, ax.([letter 'Dir'])='normal'; end
if ~isempty(spec.ticks)
    ax.([letter 'Tick'])=spec.ticks(:)';
    ax.([letter 'TickLabel'])=spec.labels;
end
label=spec.label;
if ~isempty(spec.offset)
    if isempty(label), label=spec.offset; else, label=[label '  ' spec.offset]; end
end
lab=ax.([letter 'Label']); lab.Interpreter=spec.interpreter; lab.String=label;
if isfield(spec,'color')
    ax.([letter 'Color'])=spec.color; lab.Color=spec.color;
end
end

function value=arr(fid,d)
shape=double(d.shape(:)');
assert(fseek(fid,d.offset,'bof')==0,'Invalid array position.');
[raw,n]=fread(fid,prod(shape),'*double');
assert(n==prod(shape),'Truncated numeric scene.');
value=reshape(raw,shape);
end

function o=item(xs,i)
if iscell(xs), o=xs{i}; else, o=xs(i); end
end

function m=mk(m)
switch lower(m)
    case {'','none',' '}, m='none';
    case {'d','diamond'}, m='diamond';
    case {'s','square'}, m='square';
    case {'o','circle'}, m='o';
end
end

function s=ls(s)
if isempty(s) || strcmpi(s,'none') || strcmp(s,' '), s='none'; end
end
