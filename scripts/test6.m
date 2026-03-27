%% Auto-generated MATLAB plot script - one figure per unit/cycle
data = load('test6.mat');
% data contains arrays: unit_id, cycle, sample_idx, Power1_W, RealImp_Ohm, ImgImp_Ohm
units = unique(data.unit_id);
for ui = 1:numel(units)
    u = units{ui};
    mask_u = strcmp(data.unit_id,u);
    cycles = unique(data.cycle(mask_u));
    for ci = 1:numel(cycles)
        c = cycles(ci);
        mask = mask_u & (data.cycle==c);
        figure;
        x = data.sample_idx(mask);
        plot(x, data.Power1_W(mask), '-o'); hold on;
        plot(x, data.RealImp_Ohm(mask), '-x');
        plot(x, data.ImgImp_Ohm(mask), '-s');
        xlabel('sample\_idx');
        ylabel('value');
        legend('Power1 (W)','RealImp (\Omega)','ImgImp (\Omega)');
        title(sprintf('Unit %s cycle %d', u, c));
        hold off;
    end
end
