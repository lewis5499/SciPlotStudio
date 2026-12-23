function reference_fig_truth()
% Independent graphical reference; QA only, never edits or resaves the source.
files = jsondecode(getenv('SCIPLOT_FIG_QA_INPUTS'));
dest = getenv('SCIPLOT_FIG_QA_ORACLE');
for k=1:numel(files)
    copy = fullfile(dest,sprintf('input-%d.fig', k));
    copyfile(files{k},copy);
    f = openfig(copy,'new','invisible');
    clean = onCleanup(@() delete(f));
    drawnow;
    summary = struct('class',{},'axes',{},'rows',{},'finite',{},'sum_x',{},'sum_y',{});
    ax = findall(f,'-property','XLim'); pol = findall(f,'Type','polaraxes');
    candidates=[ax(:);pol(:)]; axesCount=0;
    for j=1:numel(candidates)
        a=candidates(j);typ=get(a,'Type');
        if ~ismember(typ,{'axes','polaraxes'}) || any(arrayfun(@(old) isequal(old,a),candidates(1:j-1))),continue;end
        axesCount=axesCount+1;
        hs=allchild(a);
        for n=1:numel(hs)
            s=hs(n);
            if strcmp(typ,'polaraxes') && isprop(s,'ThetaData') && isprop(s,'RData')
                x=s.ThetaData;y=s.RData;
            elseif isprop(s,'XData') && isprop(s,'YData')
                x=s.XData;y=s.YData;
            else
                continue
            end
            if ~(isnumeric(x)&&isnumeric(y)&&numel(x)==numel(y)),continue;end
            valid=isfinite(x(:))&isfinite(y(:));
            if ~any(valid),continue;end
            summary(end+1)=struct('class',class(s),'axes',axesCount,'rows',numel(x),'finite',sum(valid),'sum_x',sum(x(valid),'all'),'sum_y',sum(y(valid),'all')); %#ok<AGROW>
        end
    end
    report=struct('axes',axesCount,'series',{summary});
    fid=fopen(fullfile(dest,sprintf('reference-%d.json',k)),'w','n','UTF-8');
    fprintf(fid,'%s',jsonencode(report));fclose(fid);
    try
        exportgraphics(f, fullfile(dest,sprintf('reference-%d.png',k)),'Resolution',110);
    catch e
        fprintf('Reference PNG: %s\n',e.message);
    end
    clear clean;
end
end
