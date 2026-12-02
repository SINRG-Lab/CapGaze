"""Set fonts, canvas dimensions, and axis positions for the study plots."""

from matplotlib import pyplot as plt, font_manager

SERIF = next((name for name in ('Times New Roman','Liberation Serif','STIXGeneral')
              if any(f.name == name for f in font_manager.fontManager.ttflist)), 'STIXGeneral')
# width, height, left spine, top spine, right spine, bottom spine
GEOMETRY = {
    'pre_rotation': (1254,1254,204,57,1206,1045),
    'cdf_mean_gaze': (1254,1254,204,43,1201,1070),
    'in_session_angular_error': (950,950,138,42,935,808),
    'cross_session_angular_error_plot': (1656,950,137,90,1642,808),
    'shapes_bar': (2683,1634,291,55,2668,1482),
    'remount_cdf': (2385,1481,284,47,2372,1226),
}


def canvas(name, serif=False, tick_size=18, label_size=22, spine_width=.8):
    w,h,left,top,right,bottom=GEOMETRY[name]
    with plt.rc_context({'font.family':SERIF if serif else 'DejaVu Sans',
                         'font.size':tick_size,'axes.labelsize':label_size,
                         'axes.linewidth':spine_width}):
        fig=plt.figure(figsize=(w/200,h/200),dpi=200)
        ax=fig.add_axes([left/w,1-bottom/h,(right-left)/w,(bottom-top)/h])
        ax.tick_params(width=spine_width,length=3)
    return fig,ax
