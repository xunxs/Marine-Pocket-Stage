# -*- coding: utf-8 -*-
"""SOFT PASTEL 3-TIER LUMINANCE palette — MARINE // POCKET STAGE (v3.1).
Clear visual depth hierarchy (NO more "white on white"):
  Tier 1 (Shell / Toolbar / Dock / Tracklist): #E4DAE9 (misty lavender-gray)
  Tier 2 (TCP / MCP cards):                    #F8F2F5 (soft pearl cream)
  Tier 3 (Arrange alternating lanes):          #EFE9F2 / #E7DFEE
"""


def light_colors():
    # Ink & soft borders
    INK       = (74, 59, 87)     # #4A3B57 soft deep plum-berry
    PLUM      = (118, 96, 128)   # #766080 muted mauve
    RASPBERRY = (162, 68, 106)   # #A2446A warm berry accent

    BORDER_LAV  = (194, 178, 210) # #C2B2D2 crisp soft frame against #E4DAE9 shell
    BORDER_ROSE = (212, 172, 192) # #D4ACC0 soft dusty rose border
    HAIRLINE    = (216, 204, 224) # #D8CCE0

    # Strawberry pink family
    PINK    = (243, 154, 177)  # #F39AB1
    PINK_L  = (250, 192, 208)  # #FAC0D0
    PINK_LL = (252, 224, 232)  # #FCE0E8
    PINK_D  = (222, 128, 156)  # #DE809C

    # Tiered neutral / pastel surfaces (THE KEY 3-TIER LADDER!)
    SHELL     = (228, 218, 233)  # #E4DAE9 Tier 1: outer chrome, toolbar, docker, tracklist
    SHELL_D   = (214, 202, 222)  # #D6CADE recessed scrollbar / inactive dock tab
    CARD      = (248, 242, 245)  # #F8F2F5 Tier 2: pearl-cream TCP / MCP card surface
    CARD_L    = (253, 250, 252)  # #FDFAFC bright control / edit field
    CARD_D    = (232, 222, 236)  # #E8DEEC
    CANVAS1   = (239, 233, 242)  # #EFE9F2 Tier 3a: arrange odd lane
    CANVAS2   = (231, 223, 238)  # #E7DFEE Tier 3b: arrange even lane
    WHITE     = (255, 253, 252)  # #FFFDFC

    # Lavender / periwinkle / indigo
    LAV      = (194, 178, 210)
    LAV_L    = (228, 220, 242)
    LAV_D    = (156, 138, 176)
    PERI     = (176, 174, 236)
    INDIGO   = (99, 101, 166)   # #6365A6
    INDIGO_L = (142, 144, 208)
    INDIGO_D = (78, 76, 132)

    # Accents
    YELLOW   = (248, 206, 34)   # #F8CE22
    YELLOW_L = (255, 232, 132)
    YELLOW_D = (206, 164, 52)
    ICE      = (196, 208, 245)  # #C4D0F5 ice-blue-white (crisp on dark LCD & meters!)
    MIST     = (208, 216, 246)
    MINT     = (140, 235, 209)  # #8CEBD1
    TEAL     = (110, 212, 194)  # #6ED4C2
    RED      = (224, 96, 132)

    # Soft light recessed meter slot (#DFD4E8 — zero heavy dark bricks!)
    METER_BG = (223, 212, 232) # #DFD4E8
    METER_INK= (106, 91, 123)   # #6A5B7B soft deep plum-mauve readout
    M_MINT   = (87, 209, 188)   # #57D1BC
    M_YEL    = (248, 206, 34)   # #F8CE22
    M_PINK   = (240, 106, 150)  # #F06A96
    M_CORAL  = (232, 86, 128)   # #E85680

    c = {
        # ---------------- Tier 1: top level chrome & toolbars (#E4DAE9)
        'col_main_bg': SHELL, 'col_main_bg2': SHELL, 'col_main_text': INK, 'col_main_text2': INDIGO,
        'col_main_textshadow': WHITE, 'col_main_3dhl': WHITE, 'col_main_3dsh': BORDER_LAV,
        'col_main_editbk': CARD_L, 'col_main_resize2': BORDER_LAV, 'col_transport_editbk': CARD_L,
        'col_toolbar_bg': SHELL, 'col_toolbar_text': INK, 'col_toolbar_text_on': RASPBERRY,
        'col_toolbar_frame': BORDER_LAV, 'col_buttonbg': CARD_L,
        'col_trans_bg': SHELL, 'col_trans_fg': INK,
        'ts_lane_bg': (251, 201, 220), 'ts_lane_text': (110, 50, 78),
        'windowtab_bg': SHELL, 'col_tsigmark': INK, 'col_offlinetext': PLUM,
        'col_routingact': TEAL, 'col_routinghl1': YELLOW_L, 'col_routinghl2': MIST,
        'toolbararmed_color': PINK, 'autogroup': WHITE, 'activetake_tag': TEAL, 'guideline_color': INDIGO_L,

        # ---------------- dockers (recessed Tier 1 so cards pop!)
        'docker_bg': SHELL, 'docker_selface': CARD, 'docker_shadow': BORDER_LAV,
        'docker_text': PLUM, 'docker_text_sel': INK, 'docker_unselface': SHELL_D,
        'col_tracklistbg': SHELL, 'col_mixerbg': SHELL,
        'tcp_list_scrollbar': (204, 190, 218), 'tcp_list_scrollbar_mouseover': PINK,
        'mcp_list_scrollbar': (204, 190, 218), 'mcp_list_scrollbar_mouseover': PINK,

        # ---------------- Tier 3: arrange / alternating lanes (#EFE9F2 / #E7DFEE)
        'col_arrangebg': CANVAS1,
        'col_tr1_bg': CANVAS1, 'col_tr2_bg': CANVAS2,
        'col_tr1_divline': (218, 206, 228), 'col_tr2_divline': (218, 206, 228),
        'col_envlane1_divline': (218, 206, 228), 'col_envlane2_divline': (218, 206, 228),
        'col_gridlines':  (189, 163, 203),   # #E2D7EA subdivision
        'col_gridlines2': (182, 157, 196),   # #D8CBE4 beat line
        'col_gridlines3': (154, 131, 183),   # #CBBCD9 measure line
        'col_cursor': PINK_D, 'col_cursor2': PINK,
        'col_seltrack': LAV_L, 'col_seltrack2': PINK_LL,
        'selcol_tr1_bg': (232, 225, 244), 'selcol_tr2_bg': (225, 217, 240),

        # ---------------- media items (macaron glass blocks w/ crisp dark plum waveforms & labels!)
        'col_peaksbg': (236, 226, 244), 'col_peaksedge': (138, 122, 178), 'col_peaksedgesel': YELLOW,
        'col_peaksedge2': (138, 122, 178), 'col_peaksedgesel2': YELLOW,
        'col_peaksfade': TEAL, 'col_peaksfade2': PINK,
        'col_tr1_peaks': (66, 54, 102), 'col_tr1_ps2': (84, 72, 124),
        'col_tr2_peaks': (66, 54, 102), 'col_tr2_ps2': (84, 72, 124),
        'col_tr1_itembgsel': (244, 236, 250), 'col_tr2_itembgsel': (244, 236, 250),
        'col_mi_bg': (232, 222, 242), 'col_mi_bg2': (242, 234, 248),
        'col_mi_fg': (66, 54, 102), 'col_mi_fg2': INK,
        'col_mi_label': (62, 48, 78), 'col_mi_label_sel': (48, 36, 64),
        'col_mi_label_float': (62, 48, 78), 'col_mi_label_float_sel': (48, 36, 64),
        'col_mi_fades': WHITE, 'col_mi_fade2': MINT,
        'selitem_dot': WHITE, 'selitem_tag': INK, 'item_grouphl': INDIGO_L,
        'take_marker': YELLOW, 'take_marker_sel': YELLOW_D,
        'locked_overlay_col': LAV, 'mute_overlay_col': LAV_D, 'inactive_take_overlay_col': SHELL_D,

        # ---------------- timeline ruler / marker lanes (Pocket Stage pink + lavender double-band!)
        'col_tl_bg': (119, 103, 174),        # #7767AE soft lavender ruler band (1.1 / 2.1)
        'col_tl_fg': (253, 248, 252),        # #FDF8FC cream-white measure numbers & main ticks
        'col_tl_fg2': (248, 235, 255),       # #F8EBFF soft mist-lavender time sub-labels & minor ticks
        'col_tl_bgsel': (172, 117, 173),     # #AC75AD soft rose-violet time selection
        'col_tl_bgsel2': (229, 209, 243),    # #F5C6DB light blush-lavender selection accent
        'marker': YELLOW, 'marker_edge': YELLOW_D, 'marker_edge_sel': RASPBERRY,
        'marker_lane_bg': (255, 212, 226),   # #FFD4E2 soft strawberry pink upper lane
        'marker_lane_text': (110, 50, 78),   # #6E324E crisp berry ink (5.4:1 contrast)
        'region': PINK, 'region_edge': PINK_D, 'region_edge_sel': INK,
        'region_lane_bg': (247, 189, 211),   # #F7BDD3 matching soft strawberry pink lane
        'region_lane_text': (110, 50, 78),   # #6E324E
        'timesig_sel_bg': (126, 116, 184),   # #7E74B8

        # ---------------- stretch markers
        'col_stretchmarker': LAV, 'col_stretchmarker_b': WHITE, 'col_stretchmarker_h0': LAV_D,
        'col_stretchmarker_h1': INDIGO, 'col_stretchmarker_h2': RED, 'col_stretchmarker_text': PLUM,
        'col_stretchmarker_tm': MINT, 'col_stretchmarkerm': TEAL,

        # ---------------- automation / envelopes
        'col_env1': PINK, 'col_env2': YELLOW, 'col_env3': PERI, 'col_env4': MINT,
        'col_env5': MIST, 'col_env6': LAV, 'col_env7': PINK_L, 'col_env8': INDIGO,
        'col_env9': TEAL, 'col_env10': YELLOW_L, 'col_env11': PINK_D, 'col_env12': MINT,
        'col_env13': INDIGO_L, 'col_env14': PERI, 'col_env15': INDIGO_D, 'col_env16': TEAL,
        'col_fadearm': RASPBERRY, 'col_fadearm2': YELLOW_D, 'col_fadearm3': INDIGO,
        'env_item_mute': RED, 'env_item_pan': YELLOW_D, 'env_item_pitch': INDIGO, 'env_item_vol': PINK_D,
        'env_sends_mute': RED, 'env_track_mute': RASPBERRY, 'env_trim_vol': PINK_D,
        'fadearea_color': MIST, 'fadezone_color': PINK_LL,

        # ---------------- VU meters (light recessed #DFD4E8 + slim Mint->Yellow->Pink segments!)
        'col_vuind1': M_MINT, 'col_vuind2': M_YEL, 'col_vuind3': M_PINK, 'col_vuind4': M_CORAL,
        'col_vutop': M_PINK, 'col_vumid': M_YEL, 'col_vubot': M_MINT, 'col_vumidi': TEAL,
        'col_vuclip': M_CORAL, 'col_vudoint': (236, 228, 244), 'col_vuintcol': METER_INK, 'col_vubg': METER_BG,

        # ---------------- MIDI editor (matching 3-tier pastel + lavender ruler)
        'midi_rulerbg': (119, 103, 174), 'midi_rulerfg': (253, 248, 252),
        'midi_grid1': CANVAS1, 'midi_grid2': CANVAS2, 'midi_grid3': BORDER_LAV,
        'midi_gridh': (214, 200, 224), 'midi_gridhc': (196, 182, 210),
        'midi_trackbg1': CARD, 'midi_trackbg2': CANVAS1,
        'midi_trackbg_outer1': SHELL, 'midi_trackbg_outer2': SHELL,
        'midi_inline_trackbg1': CANVAS1, 'midi_inline_trackbg2': CANVAS2,
        'midi_selpitch1': PINK_LL, 'midi_selpitch2': PINK_L,
        'midi_noteon_flash': YELLOW, 'midi_editcurs': PINK_D, 'midi_endpt': INDIGO_L,
        'midi_notebg': CARD_L, 'midi_notefg': INDIGO, 'midi_notemute': LAV, 'midi_notemute_sel': PINK_D,
        'midi_pkey1': WHITE, 'midi_pkey2': (98, 84, 118), 'midi_pkey3': BORDER_LAV,
        'midi_selbg': MIST, 'midi_ccbut': LAV_L, 'midi_ccbut_arrow': PLUM, 'midi_ccbut_text': INK,
        'midi_itemctl': PLUM, 'midi_leftbg': SHELL, 'midi_ofsn': LAV_D, 'midi_ofsnsel': INDIGO,
        'midioct': INDIGO, 'midioct_inline': INDIGO,
        'midifont_col_dark': INK, 'midifont_col_dark_unsel': PLUM,
        'midifont_col_light': WHITE, 'midifont_col_light_unsel': ICE,
        'midieditorlist_bg': CARD, 'midieditorlist_bg2': CANVAS1, 'midieditorlist_fg': INK, 'midieditorlist_fg2': PLUM,
        'midieditorlist_grid': HAIRLINE, 'midieditorlist_selbg': PINK_LL, 'midieditorlist_selbg2': PINK_L,
        'midieditorlist_selfg': INK, 'midieditorlist_selfg2': PLUM,
        'midieditorlist_seliabg': MIST, 'midieditorlist_seliafg': INK,

        # ---------------- generic lists / media explorer
        'genlist_bg': CARD, 'genlist_fg': INK, 'genlist_grid': HAIRLINE, 'genlist_hilite': INDIGO,
        'genlist_hilite_sel': MIST, 'genlist_selbg': INDIGO_L, 'genlist_selfg': WHITE,
        'genlist_seliabg': SHELL, 'genlist_seliafg': INK,
        'explorer_grid': HAIRLINE, 'explorer_pitchtext': INK,
        'col_explorer_sel': WHITE, 'col_explorer_seledge': INDIGO_L,
        'io_text': PLUM, 'io_3dhl': WHITE, 'io_3dsh': BORDER_LAV,
        'mcp_fx_normal': INDIGO, 'mcp_fx_bypassed': YELLOW_D, 'mcp_fx_offlined': RED,
        'mcp_fxparm_normal': INDIGO, 'mcp_fxparm_bypassed': YELLOW_D, 'mcp_fxparm_offlined': RED,
        'mcp_sends_normal': PLUM, 'mcp_sends_levels': INDIGO, 'mcp_sends_muted': RED, 'mcp_send_midihw': TEAL,
        'linkedlane_fill': YELLOW_L, 'linkedlane_outline': YELLOW_D, 'linkedlane_unsynced': INDIGO_L,
        'marquee_fill': MIST, 'marquee_outline': INDIGO_L, 'marqueezoom_fill': PINK_LL, 'marqueezoom_outline': PINK_D,
        'mouseitem_color': PINK, 'pinned_track_gap': SHELL_D, 'pinned_track_gap_unreachable': RED,
        'tcplocked_color': LAV, 'track_lane_gutter': HAIRLINE, 'track_lane_tabcol': PINK_L, 'track_lanesolo_tabcol': YELLOW,
        'playcursor_color': YELLOW, 'playrate_edited': INDIGO,
        'score_bg': CARD, 'score_fg': INK, 'score_loop': YELLOW, 'score_sel': INDIGO, 'score_timesel': (253, 244, 222),
    }
    return c
