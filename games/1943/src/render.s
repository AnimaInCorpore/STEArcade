; 1943 renderer.  The screen is the arcade raster rotated (ROT270): 224 x 256, screen x = raw y - 16, screen y = 255 -
; raw x.  Both layers scroll along the screen's vertical axis (raw x), at different speeds (the back layer, the sea, at
; half the speed of the front: clouds, islands, ships); the front layer also scrolls horizontally in a few stages.
;
; Three display rings are virtual screens scrolled by the video address (as in the Commando port): ring line l and
; l+RING_H always hold the same picture of the BACK layer (twin lines), so the band the window shows (256 lines, 32
; guard lines above and below for whole objects) is contiguous wherever it is.  The back layer's lines are drawn once,
; when they scroll into the band (all copies of the line).  Everything else is drawn every frame into the band and
; noted in the ring's damage list, which the next visit of that ring copies back from the twin lines:
;   1. the sprites of colours 10 and 11 (behind the front layer, tools/video.py), the last entry first
;   2. the front layer's tiles: whole 32 x 32 tiles, baked with their runs of lines of equal opaque masks (one Blitter
;      call per run and plane, the masks shifted to the horizontal scroll), the blank ones skipped
;   3. the other sprites, the last entry first (the generated Blitter routines of games/1942/tools/spritegen.py)
;   4. the characters (a list of the visible non-blank cells, rebuilt when the character RAM changes; movep.l)
;
; Through a bank of clouds the front layer covers most of the window: a ring then follows the FRONT layer (its mode
; ring_mode, chosen with some hysteresis from the counts of fully opaque and blank front cells in the window): its twin
; lines hold the front layer (index 0 where it is transparent), drawn once as its lines scroll in, and every frame the
; sea pass draws the back layer where the front is transparent (blank cells: two plain copies, the back layer's tiles
; being in the same columns; mixed cells: the runs of lines with transparent pixels, the masks inverted).  The sprites
; of colours 10 and 11 are drawn after the sea pass and the front cells they overlap again over them.  This mode needs
; both layers on and no horizontal front scroll.
; Nothing is drawn into the visible side bands: sprites across the window's left or right edge draw only their inner
; word (clip_part), front tiles only their words inside (front_tile .uedge / .sedge); wholly outside, they are culled.
STRIDE = 256
GAME_X = 24				; the window's first chunk in a line (the display shows 3 chunks of margin each side)
RING_H = 320
RING_ABOVE = 32
RING_LINES = RING_ABOVE+2*RING_H+32
RING_SIZE = RING_LINES*STRIDE
DMG_MAX = 700				; damage rectangles a frame (12 bytes: destination, source, words, lines)
NFSR = $40
BLT_SRC_XINC = $ffff8a20
BLT_SRC_YINC = $ffff8a22
BLT_SRC_ADDR = $ffff8a24
BLT_END1 = $ffff8a28
BLT_END2 = $ffff8a2a
BLT_END3 = $ffff8a2c
BLT_DST_XINC = $ffff8a2e
BLT_DST_YINC = $ffff8a30
BLT_DST_ADDR = $ffff8a32
BLT_COUNT = $ffff8a36
BLT_HOP_OP = $ffff8a3a
BLT_CTRL = $ffff8a3c
BLT_SKEW = $ffff8a3d
; the Z80's video latches (in the block: address a at G_Z80 + a - $10000)
Z_CHR = G_Z80+$d000-$10000
Z_SCROLL = G_Z80+$d800-$10000

; No pass waits for the border timers: their events come early and sync themselves to the video (engine/rt/borders.s);
; a HOG pass over BLIT_PIECE words runs in pieces (blit_go), so that none holds the CPU more than ~1.5 lines.
wait_b	macro
	endm
; Y count in \1 (a data register): the pass of 2 words a line, whole when it is at most BLIT_PIECE words
go2	macro
	cmp.w	#BLIT_PIECE/2,\1
	bhi.s	.p\@
	move.b	#$c0,(a6)
	bra.s	.d\@
.p\@:	bsr	blit_go
.d\@:
	endm

 section text,code
init_video:
 move.l #screen_area+255,d0
 clr.b d0
 add.l #RING_ABOVE*STRIDE,d0
 lea ring_base,a0
 moveq #2,d1
.rings:
 move.l d0,(a0)+
 add.l #RING_SIZE,d0
 dbf d1,.rings
 move.b #(STRIDE-160)/2,$ffff820f.w
 clr.b $ffff8265.w
 move.l ring_base,d0
 sub.l #PIC_TOP*STRIDE,d0
 bsr show_address
 movem.l ste_pal,d0-d7
 movem.l d0-d7,shown_pal
 lea screen_area,a0
 move.l #(3*RING_SIZE+256)/16-1,d0
.clear:
 clr.l (a0)+
 clr.l (a0)+
 clr.l (a0)+
 clr.l (a0)+
 subq.l #1,d0
 bpl.s .clear
 clr.l ring_valid
 lea ring_dmg,a0
 move.l a0,ring_dmg_end
 lea DMG_MAX*12(a0),a0
 move.l a0,ring_dmg_end+4
 lea DMG_MAX*12(a0),a0
 move.l a0,ring_dmg_end+8
 lea chr_offsets,a0		; cell: column c = cell / 32 (x = 8c - 16), row r = cell & 31 (y = 248 - 8r)
 moveq #0,d0
.offset:
 move.w d0,d1
 and.w #31,d1
 lsl.w #3,d1
 neg.w d1
 add.w #248,d1
 mulu #STRIDE,d1
 move.w d0,d2
 lsr.w #5,d2
 subq.w #2,d2
 move.w d2,d3
 asr.w #1,d2
 lsl.w #3,d2
 ext.l d2
 add.l d2,d1
 and.w #1,d3
 add.w d3,d1
 add.l #GAME_X,d1
 move.l d1,(a0)+
 addq.w #1,d0
 cmp.w #1024,d0
 blo.s .offset
 st chr_full
 move.w #-1,mode_cnt_col
 bsr cache_clear
 move.w #0,shown_idx
 move.w #1,prev_idx
 rts
show_address:
 move.l d0,-(sp)
 move.b 1(sp),$ffff8201.w
 move.b 2(sp),$ffff8203.w
 move.b 3(sp),$ffff820d.w
 addq.l #4,sp
 rts
vbl_video:
 movem.l d0-d1,-(sp)
 move.w shown_idx,prev_idx
 moveq #0,d1
 move.b frame_ready,d1
 beq .out
 clr.b frame_ready
 subq.w #1,d1
 move.w d1,shown_idx
 move.l flip_addr,d0
 bsr show_address
.out:
 movem.l (sp)+,d0-d1
 rts

; One frame into a ring that is not shown, not waiting to be shown and was not shown until the last VBL (Hatari
; scans that one out once more).  The finished ring is published with one store (frame_ready = ring + 1).
render_frame:
.snapshot:
 move.w shown_idx,d1
 move.w prev_idx,d2
 moveq #0,d3
 move.b frame_ready,d3
 cmp.w shown_idx,d1
 bne .snapshot
 subq.w #1,d3
 moveq #0,d0
.pick:
 cmp.w d1,d0
 beq .next
 cmp.w d2,d0
 beq .next
 cmp.w d3,d0
 bne .chosen
.next:
 addq.w #1,d0
 cmp.w #3,d0
 blo .pick
 st frame_dirty			; (no ring free: the next idle point draws)
 rts
.chosen:
 move.w d0,draw_idx
 bsr ring_update
 tst.b cur_ff
 bne.s .ff
 btst #6,g_layers
 beq.s .no_sprites1
 bsr sprite_lists
 lea spr_behind,a0
 move.l spr_behind_end,a1
 bsr draw_sprites		; (colours 10 and 11: behind the front layer)
.no_sprites1:
 btst #4,g_layers
 beq.s .no_front
 bsr draw_front
.no_front:
 bra.s .sprites2
.ff:
 bsr sea_pass			; (the front layer is in the ring: the back layer where it is transparent)
 btst #6,g_layers
 beq.s .sprites2
 bsr sprite_lists
 lea spr_behind,a0
 move.l spr_behind_end,a1
 bsr draw_sprites
 bsr front_over_behind		; (and the front cells over them again)
.sprites2:
 btst #6,g_layers
 beq.s .no_sprites2
 lea spr_front,a0
 move.l spr_front_end,a1
 bsr draw_sprites
.no_sprites2:
 tst.b g_control
 bpl.s .no_chars
 bsr draw_chars
.no_chars:
 move.w draw_idx,d0
 lsl.w #2,d0
 lea ring_dmg_end,a0
 move.l dmg_ptr,(a0,d0.w)
 move.l draw_base,d0
 sub.l #PIC_TOP*STRIDE,d0
 move.l d0,flip_addr
 move.w draw_idx,d0
 addq.b #1,d0
 move.b d0,frame_ready
 rts

; ---- the back layer -------------------------------------------------------------------------------------------------
; Bring ring draw_idx up to the back layer's scroll: restore its damage, move its window by the scroll since its last
; visit and draw the map lines that came into the band (a first use, a change of the back layer's enable or a jump of
; more than 200 lines draws the band whole).  draw_base = the window's line 0.  Window line y shows map line
; M = bx + 255 - y (bx = the back scroll, D803-D804), buffer line ring_top + y.
ring_update:
 move.w draw_idx,d0
 move.w d0,d1
 add.w d1,d1
 move.w d1,ring_off2
 lsl.w #2,d0
 lea ring_base,a0
 move.l (a0,d0.w),ring_addr
 lea ring_dmg,a1
 move.w draw_idx,d1
 mulu #DMG_MAX*12,d1
 add.l d1,a1
 move.l a1,dmg_start
 moveq #0,d0
 move.b Z_SCROLL+3,d0
 moveq #0,d1
 move.b Z_SCROLL+4,d1
 lsl.w #8,d1
 or.w d0,d1
 move.w d1,cur_bx
 moveq #0,d0
 move.b Z_SCROLL,d0
 moveq #0,d1
 move.b Z_SCROLL+1,d1
 lsl.w #8,d1
 or.w d0,d1
 move.w d1,cur_fx
 move.b g_layers,d0
 and.b #$20,d0
 move.b d0,cur_back
 bsr choose_mode		; -> cur_ff
 move.w draw_idx,d2
 lea ring_valid,a0
 tst.b (a0,d2.w)
 beq .full
 lea ring_mode,a0
 move.b cur_ff,d0
 cmp.b (a0,d2.w),d0
 bne .full
 lea ring_back,a0
 move.b cur_back,d0
 cmp.b (a0,d2.w),d0
 bne .full
 move.w ring_off2,d2
 lea ring_bx,a0
 move.w cur_bx,d0
 tst.b cur_ff
 beq.s .follow
 move.w cur_fx,d0		; (front-follow: the front layer's scroll)
.follow:
 sub.w (a0,d2.w),d0		; the scroll since the last visit
 move.w d0,d7
 bpl.s .positive
 neg.w d7
.positive:
 cmp.w #200,d7
 bhi .full
 move.w d0,scroll_d
 move.w ring_off2,d2
 lea ring_bx,a0
 add.w d0,(a0,d2.w)		; (the scroll the ring follows)
 lea ring_top,a0
 move.w (a0,d2.w),d1
 move.w d1,old_top
 sf top_wrapped
 sub.w scroll_d,d1		; (bx + 1: the picture one line down, the window one line up in the ring)
 bpl.s .t1
 add.w #RING_H,d1
 st top_wrapped
.t1:
 cmp.w #RING_H,d1
 blo.s .t2
 sub.w #RING_H,d1
 st top_wrapped
.t2:
 move.w d1,(a0,d2.w)
 move.w d1,cur_top
 bsr cover_setup
 bsr restore_damage
 tst.b cur_ff
 beq.s .no_clean
 tst.b top_wrapped
 beq.s .no_clean
 bsr ff_clean
.no_clean:
 move.w scroll_d,d0
 beq.s .base
 bmi.s .down
 move.w #-RING_ABOVE,d1		; scrolled forward: window lines -32 .. -32 + d - 1 are new
 bra.s .lines
.down:
 neg.w d0			; backward: 288 - d .. 287
 move.w #256+32,d1
 sub.w d0,d1
.lines:
 bsr back_lines
.base:
 move.l ring_addr,d0
 moveq #0,d1
 move.w cur_top,d1
 lsl.l #8,d1
 add.l d1,d0
 move.l d0,draw_base
 move.l dmg_start,dmg_ptr
 rts
.full:
 move.w draw_idx,d2
 lea ring_valid,a0
 st (a0,d2.w)
 lea ring_back,a0
 move.b cur_back,(a0,d2.w)
 lea ring_mode,a0
 move.b cur_ff,(a0,d2.w)
 move.w ring_off2,d2
 lea ring_bx,a0
 move.w cur_bx,(a0,d2.w)
 tst.b cur_ff
 beq.s .fb
 move.w cur_fx,(a0,d2.w)	; (front-follow: the front layer's scroll)
.fb:
 lea ring_top,a0
 clr.w (a0,d2.w)
 clr.w cur_top
 bsr cover_setup			; (for the ring's horizontal front scroll)
 move.w #-RING_ABOVE,d1
 move.w #RING_ABOVE+256+32,d0
 bsr back_lines
 bra .base

; d1 = the first window line (-32 .. 287), d0 = lines: the back layer's lines there, into every copy in the ring.
back_lines:
 subq.w #1,d0
.line:
 movem.w d0-d1,-(sp)
 bsr back_line
 movem.w (sp)+,d0-d1
 addq.w #1,d1
 dbf d0,.line
 rts

; d1 = a window line: map line M = bx + 255 - y; 14 chunks (the window) of the 8 tiles of map column M / 32 at
; their line 31 - (M & 31), or black when the layer is off, into buffer line b = top + y (mod RING_H), b + RING_H,
; b + 2 RING_H (b < 32) and b - RING_H (b >= RING_H - 32).  Front-follow: the front layer's line (M = fx + 255 - y,
; index 0 where it is transparent).
back_line:
 move.w cur_top,d2
 add.w d1,d2
 bpl.s .b1
 add.w #RING_H,d2
.b1:
 cmp.w #RING_H,d2
 blo.s .b2
 sub.w #RING_H,d2
.b2:
 lea back_ptrs,a2		; the 8 source lines
 tst.b cur_ff
 bne.s .front
 move.w cur_bx,d3
 add.w #255,d3
 sub.w d1,d3			; M
 tst.b cur_back
 beq.s .black
 moveq #31,d4
 and.w d3,d4
 eor.w #31,d4
 lsl.w #4,d4			; (line 31 - (M & 31)) * 16
 lsr.w #5,d3			; the map column
 lsl.w #4,d3			; (8 words a column)
 lea back_map,a0
 add.w d3,a0
 lea back_tiles,a1
 moveq #7,d5
.tile:
 moveq #0,d6
 move.w (a0)+,d6
 moveq #9,d7
 lsl.l d7,d6			; (512 bytes a tile)
 add.l a1,d6
 add.l d4,d6
 move.l d6,(a2)+
 dbf d5,.tile
 bra .copies
.black:
 moveq #7,d5
.zero:
 move.l #zero_line,(a2)+
 dbf d5,.zero
 bra.s .copies
.front:
 move.w cur_fx,d3
 add.w #255,d3
 sub.w d1,d3			; M
 moveq #31,d4
 and.w d3,d4
 eor.w #31,d4
 lsl.w #4,d4			; (line 31 - (M & 31)) * 16
 lsr.w #5,d3
 moveq #0,d5
 move.w d3,d5
 lsl.l #5,d5			; (8 longs a column)
 lea front_map,a0
 add.l d5,a0
 lea front_tiles-1,a1
 lea front_buf,a3		; (the front tiles' lines are plane-interleaved: reordered into chunks of 4 plane words)
 moveq #7,d5
.ftile:
 move.l a3,(a2)+
 move.l (a0)+,d6
 bne.s .fsome
 clr.l (a3)+
 clr.l (a3)+
 clr.l (a3)+
 clr.l (a3)+
 dbf d5,.ftile
 bra.s .copies
.fsome:
 bclr #31,d6
 add.l a1,d6
 add.l d4,d6
 move.l d6,a4
 move.w (a4),(a3)+		; p0w0 p0w1 p1w0 p1w1 p2w0 p2w1 p3w0 p3w1 -> p0w0 p1w0 p2w0 p3w0 p0w1 p1w1 p2w1 p3w1
 move.w 4(a4),(a3)+
 move.w 8(a4),(a3)+
 move.w 12(a4),(a3)+
 move.w 2(a4),(a3)+
 move.w 6(a4),(a3)+
 move.w 10(a4),(a3)+
 move.w 14(a4),(a3)+
 dbf d5,.ftile
.copies:
 move.w d2,d0
 bsr.s .put
 move.w d2,d0
 add.w #RING_H,d0
 bsr.s .put
 cmp.w #32,d2
 bhs.s .no_third
 move.w d2,d0
 add.w #2*RING_H,d0
 bsr.s .put
.no_third:
 cmp.w #RING_H-32,d2
 blo.s .done
 move.w d2,d0
 sub.w #RING_H,d0
 bsr.s .put
.done:
 rts
; d0 = a buffer line: the 14 chunks from back_ptrs
.put:
 ext.l d0
 lsl.l #8,d0
 move.l ring_addr,a1
 add.l d0,a1
 lea GAME_X(a1),a1
 lea back_ptrs,a2
 move.l (a2)+,a0
 move.l 8(a0),(a1)+		; (tile 0: its right chunk only)
 move.l 12(a0),(a1)+
 rept 6
 move.l (a2)+,a0
 movem.l (a0),d3-d6
 movem.l d3-d6,(a1)
 lea 16(a1),a1
 endr
 move.l (a2)+,a0
 move.l (a0)+,(a1)+		; (tile 7: its left chunk only)
 move.l (a0)+,(a1)+
 rts

; The ring's mode (cur_ff): front-follow when the front layer covers the window more than the back layer shows, back-
; follow when it is the other way round (hysteresis: 16 cells of the 72), back-follow unless both layers are on and
; the front layer has no horizontal scroll.
FF_HYST = 16
choose_mode:
 sf cur_ff
 move.b g_layers,d0
 and.b #$30,d0
 cmp.b #$30,d0
 bne .out
 tst.b Z_SCROLL+2
 bne .out
 move.w cur_fx,d1
 lsr.w #5,d1			; the first front column
 move.w mode_cnt_col,d0		; (the counts of the same window: kept)
 cmp.w d1,d0
 bne.s .count
 movem.w mode_cnt,d4-d5
 bra.s .counted
.count:
 move.w d1,mode_cnt_col
 moveq #0,d4			; opaque cells
 moveq #0,d5			; blank cells
 lea front_map,a1
 moveq #8,d3
.column:
 moveq #0,d0
 move.w d1,d0
 and.w #2047,d0
 lsl.l #5,d0
 lea (a1,d0.l),a0
 moveq #7,d2
.cell:
 move.l (a0)+,d0
 bne.s .some
 addq.w #1,d5
 bra.s .next
.some:
 bpl.s .next
 addq.w #1,d4
.next:
 dbf d2,.cell
 addq.w #1,d1
 dbf d3,.column
 movem.w d4-d5,mode_cnt
.counted:
 move.w draw_idx,d2
 lea ring_valid,a0
 tst.b (a0,d2.w)
 beq.s .fresh
 lea ring_mode,a0
 tst.b (a0,d2.w)
 bne.s .was_ff
.fresh:
 sub.w d5,d4			; back-follow until the opaque cells outnumber the blank ones by FF_HYST
 cmp.w #FF_HYST,d4
 blt.s .out
 st cur_ff
 rts
.was_ff:
 sub.w d4,d5			; front-follow until the blank cells outnumber the opaque ones by FF_HYST
 cmp.w #FF_HYST,d5
 bge.s .out
 st cur_ff
.out:
 rts

; Before the damage of a ring is restored: whether the rectangles of fully opaque front tiles may be left where the new
; frame's opaque tiles cover them (back-follow, the front layer on, its horizontal scroll that of the ring's last visit).
cover_setup:
 sf cover_ok
 moveq #0,d0
 move.b Z_SCROLL+2,d0		; fy
 move.w ring_off2,d2
 lea ring_fy,a0
 move.w (a0,d2.w),d1
 move.w d0,(a0,d2.w)
 tst.b cur_ff
 bne.s .no
 btst #4,g_layers
 beq.s .no
 cmp.w d0,d1
 bne.s .no
 move.w d0,cover_fy
 moveq #0,d0
 move.b Z_SCROLL,d0
 moveq #0,d1
 move.b Z_SCROLL+1,d1
 lsl.w #8,d1
 or.w d0,d1
 add.w #255,d1
 move.w d1,cover_fx		; fx + 255: window line y shows front map line fx + 255 - y
 st cover_ok
.no:
 rts

; Front-follow, the window wrapped at the ring's end: the lines of the old band that are not in the new one become the
; twins of new band lines, and they hold the sea of the last visit (the sea pass is not damage): copied back from their
; twins.  Scrolled forward (the top below 0, now + RING_H): old lines top - 32 .. top - d + 287 from 320 lines below;
; backward (the top beyond RING_H): old lines top - d - 32 .. top + 287 from 320 lines above.
ff_clean:
 move.w old_top,d0
 move.w scroll_d,d1
 bmi.s .back
 sub.w #32,d0			; first line
 move.w #320,d3
 sub.w d1,d3			; lines: 320 - d
 move.l #RING_H*STRIDE,d4
 bra.s .go
.back:
 sub.w d1,d0
 sub.w #32,d0			; first line: top - d - 32
 move.w #320,d3
 add.w d1,d3			; lines: 320 + d
 move.l #-RING_H*STRIDE,d4
.go:
 tst.w d3
 ble .out
 ext.l d0
 lsl.l #8,d0
 add.l ring_addr,d0
 add.l #GAME_X,d0		; the first line's window chunk 0
 move.w #$ffff,BLT_END1.w
 move.w #$ffff,BLT_END2.w
 move.w #$ffff,BLT_END3.w
 move.w #2,BLT_SRC_XINC.w
 move.w #2,BLT_DST_XINC.w
 move.w #STRIDE+2-2*28,BLT_SRC_YINC.w	; (the 56 words of a line in two halves: no pass longer than ~half a line)
 move.w #STRIDE+2-2*28,BLT_DST_YINC.w
 move.w #$0203,BLT_HOP_OP.w
 clr.b BLT_SKEW.w
.burst:
 moveq #16,d1
 cmp.w d1,d3
 bhs.s .n
 move.w d3,d1
.n:
 move.l d0,d2
 add.l d4,d2
 move.w #28,BLT_COUNT.w
 move.l d2,BLT_SRC_ADDR.w
 move.l d0,BLT_DST_ADDR.w
 move.w d1,BLT_COUNT+2.w
 bsr blit_go
 add.l #2*28,d2
 move.l d2,BLT_SRC_ADDR.w
 move.l d0,d2
 add.l #2*28,d2
 move.l d2,BLT_DST_ADDR.w
 move.w d1,BLT_COUNT+2.w
 bsr blit_go
 add.l #16*STRIDE,d0
 sub.w d1,d3
 bgt.s .burst
.out:
 rts

; The damage list of the ring (dmg_start .. its end): copied back from the twin lines.  A rectangle of a fully opaque
; front tile (words bit 15) is left when the new frame's front tiles at its first and last line are fully opaque too:
; they draw over all of it.
restore_damage:
 move.w draw_idx,d0
 lsl.w #2,d0
 lea ring_dmg_end,a0
 move.l (a0,d0.w),a3
 move.l dmg_start,a2
 move.w #$ffff,BLT_END1.w
 move.w #$ffff,BLT_END2.w
 move.w #$ffff,BLT_END3.w
 move.w #2,BLT_SRC_XINC.w
 move.w #2,BLT_DST_XINC.w
 move.w #$0203,BLT_HOP_OP.w
 clr.b BLT_SKEW.w
 bra .test
.rect:
 move.l (a2)+,d0
 move.l (a2)+,d1
 move.w (a2)+,d2
 move.w (a2)+,d3
 bclr #15,d2
 beq .copy
 tst.b cover_ok
 beq .copy
 move.l d0,d4
 sub.l ring_addr,d4
 move.l d4,d5
 asr.l #8,d5			; its buffer line
 sub.w cur_top,d5		; its window line in the new frame
 bmi .copy			; (inside the window: the tiles there are drawn whole; above it, a tile may start
 move.w d5,d6			; above the band and is not drawn)
 add.w d3,d6
 subq.w #1,d6			; its last
 cmp.w #255,d6
 bgt .copy
 and.w #$ff,d4
 sub.w #GAME_X,d4
 add.w d4,d4			; x (8 bytes a chunk, 16 pixels)
 add.w #16,d4
 add.w cover_fy,d4
 and.w #255,d4
 lsr.w #5,d4			; the map row (raw y / 32)
 lea front_map,a0
 move.w cover_fx,d7
 sub.w d5,d7			; the front map line at the first line
 bsr.s .opaque
 beq .copy
 move.w cover_fx,d7
 sub.w d6,d7
 bsr.s .opaque
 bne .test			; (covered: left)
.copy:
 cmp.w #BLIT_PIECE,d2
 bls.s .whole
 move.w d2,d5			; (wider than a piece: in two halves, no pass longer than ~half a line)
 lsr.w #1,d2
 sub.w d2,d5			; the right half's words
 bsr.s .part
 add.w d2,d2
 ext.l d2
 add.l d2,d0
 add.l d2,d1
 move.w d5,d2
.whole:
 bsr.s .part
 bra.s .test
; the copy of d2 words x d3 lines, d1 -> d0
.part:
 move.w d2,d4
 add.w d4,d4
 neg.w d4
 add.w #STRIDE+2,d4
 move.w d4,BLT_SRC_YINC.w
 move.w d4,BLT_DST_YINC.w
 move.w d2,BLT_COUNT.w
 move.l d1,BLT_SRC_ADDR.w
 move.l d0,BLT_DST_ADDR.w
 move.w d3,BLT_COUNT+2.w
 bra blit_go_copy
.test:
 cmp.l a3,a2
 blo .rect
 rts

; d7 = a front map line, d4 = a map row: Z clear when that cell is fully opaque (bit 31 of front_map)
.opaque:
 lsr.w #5,d7
 moveq #0,d5
 move.w d7,d5
 lsl.w #3,d5
 add.w d4,d5
 lsl.l #2,d5
 btst #7,(a0,d5.l)
 rts

; d2 = the address of a rectangle's first line and chunk, d0 = its window line, d1 = lines (at most 16: short HOG
; bursts), d3 = words a line: into the damage list with its twin as the source (split at buffer line RING_H).
; Keeps all registers.
add_damage:
 move.l a0,-(sp)
 move.w d0,-(sp)
 move.l dmg_ptr,a0
 add.w cur_top,d0		; (the buffer line)
 cmp.w #RING_H,d0
 bge.s .lower
 add.w d1,d0
 cmp.w #RING_H,d0
 bgt.s .split
 move.l d2,(a0)+		; above line RING_H: the twin RING_H lines below
 move.l d2,(a0)
 add.l #RING_H*STRIDE,(a0)+
 move.w d3,(a0)+
 move.w d1,(a0)+
 move.l a0,dmg_ptr
 move.w (sp)+,d0
 move.l (sp)+,a0
 rts
.lower:
 move.l d2,(a0)+		; from line RING_H on: the twin RING_H lines above
 move.l d2,(a0)
 sub.l #RING_H*STRIDE,(a0)+
 move.w d3,(a0)+
 move.w d1,(a0)+
 move.l a0,dmg_ptr
 move.w (sp)+,d0
 move.l (sp)+,a0
 rts
.split:
 movem.l d1-d2/d4,-(sp)
 sub.w d1,d0			; (the buffer line again)
 move.w #RING_H,d4
 sub.w d0,d4			; the lines above RING_H
 sub.w d4,d1
 move.l d2,(a0)+
 move.l d2,(a0)
 add.l #RING_H*STRIDE,(a0)+
 move.w d3,(a0)+
 move.w d4,(a0)+
 ext.l d4
 lsl.l #8,d4
 add.l d4,d2
 move.l d2,(a0)+
 move.l d2,(a0)
 sub.l #RING_H*STRIDE,(a0)+
 move.w d3,(a0)+
 move.w d1,(a0)+
 move.l a0,dmg_ptr
 movem.l (sp)+,d1-d2/d4
 move.w (sp)+,d0
 move.l (sp)+,a0
 rts

; ---- the front layer ------------------------------------------------------------------------------------------------
; Map column c covers raw x 32c - fx .. +31 (fx = D800-D801): its tiles' first window line is 224 - (32c - fx); row r
; covers raw y (32r - fy) & 255 .. +31 (fy = D802), window x = that - 16, and wraps at raw y 256 (drawn again 256
; pixels to the left).
draw_front:
 moveq #0,d0
 move.b Z_SCROLL,d0
 moveq #0,d1
 move.b Z_SCROLL+1,d1
 lsl.w #8,d1
 or.w d0,d1			; fx
 move.w d1,d0
 and.w #31,d0
 add.w #224,d0
 move.w d0,front_y		; the first column's line: 224 - rx, rx = -(fx & 31)
 lsr.w #5,d1
 move.w d1,front_col
 move.w #2,BLT_SRC_XINC.w	; (the Blitter's constants of the front tiles)
 move.w #8,BLT_DST_XINC.w
 move.w #$0203,BLT_HOP_OP.w
 move.w #$ffff,BLT_END2.w
 lea BLT_SRC_ADDR.w,a3
 lea BLT_DST_ADDR.w,a4
 lea BLT_COUNT+2.w,a5
 lea BLT_CTRL.w,a6
 lea front_xs,a0		; the rows' window x: raw y (32r - fy) & 255, - 16
 moveq #0,d2
 move.b Z_SCROLL+2,d2
 neg.w d2
 moveq #7,d0
.xs:
 move.w d2,d1
 and.w #255,d1
 sub.w #16,d1
 move.w d1,(a0)+
 add.w #32,d2
 dbf d0,.xs
 moveq #8,d7			; nine columns
.column:
 cmp.w #-32,front_y
 ble.s .done			; (rx > 255: off the window)
 moveq #0,d0
 move.w front_col,d0
 and.w #2047,d0
 lsl.l #5,d0
 lea front_map,a0
 add.l d0,a0			; the column's 8 cells
 lea front_xs,a1
 moveq #7,d6
.row:
 move.l (a0)+,d0
 bne.s .tile
 addq.l #2,a1
 dbf d6,.row
 bra.s .next
.tile:
 movem.l a0-a1,-(sp)
 bclr #31,d0			; (fully opaque)
 sne front_full
 lea front_tiles-1,a0
 add.l d0,a0
 move.w (a1),front_x
 bsr front_tile
 cmp.w #224-16,front_x
 ble.s .one
 sub.w #256,front_x		; (wraps at raw y 256)
 bsr front_tile
.one:
 movem.l (sp)+,a0-a1
 addq.l #2,a1
 dbf d6,.row
.next:
 addq.w #1,front_col
 sub.w #32,front_y
 dbf d7,.column
.done:
 rts

; a0 = a baked front tile (32 lines of 4 planes x 2 words, then its runs: those drawn a plane at a time, those drawn a
; line at a time, see tools/assets.py), front_x / front_y = its window position (whole: up to 31 lines beyond the
; window).  A plane at a time: one Blitter call per plane, Y count = the run's lines; a line at a time: one call per
; line, Y count = the 4 planes, the source advancing by itself.  Across the window's left or right edge only the words
; inside are drawn (.uedge, .sedge); above and below the window tiles are drawn whole.
; a3-a6 = the Blitter's source, destination, Y count and control registers (draw_front).
FT_LINE = 4				; (as in tools/assets.py: runs of fewer lines go line by line)
front_tile:
 movem.l d6-d7/a0,-(sp)
 move.w front_x,d0
 asr.w #4,d0			; the first chunk
 moveq #15,d5
 and.w front_x,d5		; shift
 beq.s .unshifted
 cmp.w #11,d0			; shifted: 3 chunks
 bhi .sedge			; (unsigned: across the window's left or right edge, or outside)
 move.l #-1,ft_m12
 move.w #-1,ft_m3
 moveq #3,d4
 moveq #0,d6			; (source offset: both words)
 bra.s .placed
.unshifted:
 moveq #2,d4
 moveq #0,d6
 cmp.w #12,d0
 bhi .uedge			; (unsigned: across an edge, or outside)
.placed:
 move.w d0,obj_chunk
 lsl.w #3,d0
 move.w front_y,d2
 add.w cur_top,d2		; (the band is contiguous: no wrap)
 ext.l d2
 lsl.l #8,d2
 add.l ring_addr,d2
 ext.l d0
 add.l d0,d2
 add.l #GAME_X,d2		; d2 = the first drawn chunk of its first line
 move.l d2,obj_addr
 add.w d6,a0			; (the right word: the source 2 bytes on)
 move.w d4,d3
 lsl.w #2,d3			; words a line (damage)
 tst.b front_nodmg
 bne.s .no_dmg			; (front-follow: what it draws is in the twin lines already)
 tst.b front_full
 beq.s .dmg
 tst.w d5
 bne.s .dmg
 cmp.w #2,d4
 bne.s .dmg
 or.w #$8000,d3			; (fully opaque, both words: restore_damage may leave it)
.dmg:
 move.w front_y,d0
 moveq #16,d1
 bsr add_damage
 add.l #16*STRIDE,d2
 add.w #16,d0
 bsr add_damage
.no_dmg:
 lea 514(a0),a1
 sub.w d6,a1			; the runs (after the offset of the sea's runs)
 move.w d4,BLT_COUNT.w		; X count = the chunks (a word of each)
 tst.w d5
 bne .general
 cmp.w #2,d4
 bne .general
 ; unshifted, both words: the runs drawn a plane at a time
 clr.b BLT_SKEW.w
 move.w #14,BLT_SRC_YINC.w	; (to the plane's next line: 16 - 2)
 move.w #STRIDE-8,BLT_DST_YINC.w
 move.l obj_addr,d6
.prun:
 move.w (a1)+,d1		; lines
 beq .lines
 movem.w (a1)+,d0/d2-d4		; source offset, destination offset, masks
 move.w d3,BLT_END1.w
 move.w d4,BLT_END3.w
 lea (a0,d0.w),a2
 add.l d6,d2
 rept 4
 move.l a2,(a3)
 move.l d2,(a4)
 move.w d1,(a5)
 go2 d1
 addq.l #4,a2
 addq.l #2,d2
 endr
 bra .prun
.lines:					; then those drawn a line at a time
 move.w #2,BLT_SRC_YINC.w	; (to the line's next plane)
 move.w #-6,BLT_DST_YINC.w
 moveq #4,d5
 move.l #STRIDE,d7
.lrun:
 move.w (a1)+,d1
 beq .out
 movem.w (a1)+,d0/d2-d4
 move.w d3,BLT_END1.w
 move.w d4,BLT_END3.w
 lea (a0,d0.w),a2
 move.l a2,(a3)			; (the source advances by a line with each call)
 add.l d6,d2
 subq.w #1,d1
.line:
 move.l d2,(a4)
 move.w d5,(a5)
 move.b #$c0,(a6)
 add.l d7,d2
 dbf d1,.line
 bra .lrun

; shifted or one word only: the run's masks cut to the chunks, the Blitter's increments per mode
.general:
 moveq #2,d0
 cmp.w #1,d4
 bne.s .src
 moveq #4,d0			; (one word of the two: skip the other)
.src:
 move.w d0,line_syinc
 move.w d4,d0
 subq.w #1,d0
 lsl.w #3,d0
 neg.w d0
 addq.w #2,d0
 move.w d0,line_dyinc		; to the next plane of the line: 2 - 8 * (chunks - 1)
 move.w d4,d0
 lsl.w #3,d0
 neg.w d0
 add.w #STRIDE+8,d0
 move.w d0,run_dyinc		; to the next line of a plane: STRIDE - 8 * (chunks - 1)
 moveq #18,d0
 sub.w d4,d0
 sub.w d4,d0
 move.w d0,run_syinc		; to the next line of a plane: 16 - 2 * words read
 move.b d5,d0
 beq.s .skew
 or.b #NFSR,d0
.skew:
 move.b d0,BLT_SKEW.w
 st line_mode			; (the Blitter's increments are set for neither mode yet)
 moveq #2,d7			; (two lists)
.grun:
 move.w (a1)+,d1		; lines
 bne.s .grun1
 subq.w #1,d7
 bne.s .grun
 bra .runs_done
.grun1:
 move.w (a1)+,d0		; source offset
 move.w (a1)+,obj_dst		; destination offset
 move.w (a1)+,d2		; masks
 move.w (a1)+,d3
 tst.w d5
 bne.s .shifted
 tst.w d6
 beq.s .left
 move.w d3,BLT_END1.w		; (the right word alone)
 bra.s .masked
.left:
 move.w d2,BLT_END1.w
 bra.s .masked
.shifted:
 swap d2
 move.w d3,d2			; the 32 opaque pixels
 move.l d2,d6
 lsr.l d5,d6			; words 0, 1 of the 48
 move.w d7,-(sp)
 moveq #16,d7
 sub.w d5,d7
 lsl.w d7,d3			; word 2: the low word << (16 - shift)
 move.w (sp)+,d7
 and.w ft_m3,d3			; (across an edge: the band words' masks 0)
 and.l ft_m12,d6
 move.w d3,BLT_END3.w
 move.w d6,BLT_END2.w
 swap d6
 move.w d6,BLT_END1.w
 moveq #0,d6
.masked:
 move.l obj_addr,d2
 moveq #0,d3
 move.w obj_dst,d3
 add.l d3,d2			; the run's first line
 lea (a0,d0.w),a2		; its source
 cmp.w #FT_LINE,d1
 blt.s .glines
 tst.w d5
 bne.s .glines			; (shifted: the source words of a plane line are not followed by the next line's)
 tst.b line_mode		; a plane at a time
 beq.s .run_regs
 sf line_mode
 move.w run_syinc,BLT_SRC_YINC.w
 move.w run_dyinc,BLT_DST_YINC.w
.run_regs:
 moveq #3,d3
.plane:
 move.l a2,(a3)
 move.l d2,(a4)
 move.w d1,(a5)
 go2 d1
 addq.l #4,a2
 addq.l #2,d2
 dbf d3,.plane
 bra .grun
.glines:
 tst.b line_mode		; a line at a time
 bgt.s .line_regs
 move.b #1,line_mode
 move.w line_syinc,BLT_SRC_YINC.w
 move.w line_dyinc,BLT_DST_YINC.w
.line_regs:
 move.l a2,(a3)
 subq.w #1,d1
 moveq #4,d3
.gline:
 move.l d2,(a4)
 move.w d3,(a5)
 move.b #$c0,(a6)
 add.l #STRIDE,d2
 dbf d1,.gline
 bra .grun
.runs_done:
.out:
 movem.l (sp)+,d6-d7/a0
 rts

; Across the window's left or right edge (the edges lie on chunks): only the words inside the window.  Unshifted
; (chunk -1 or 13): one word, the right one (source 2 bytes on) at chunk 0 or the left one at chunk 13, through the
; general path's one-word mode.  Shifted (chunks -2 .. 0, -1 .. 1, 12 .. 14, 13 .. 15): the 3 words with the band
; words' end masks 0 (ft_m12: END1 and END2, ft_m3: END3), the damage only the chunks inside.
.uedge:
 addq.l #1,ft_uclips
 moveq #1,d4
 cmp.w #-1,d0
 bne.s .u13
 moveq #2,d6			; (the right word)
 moveq #0,d0
 bra .placed
.u13:
 cmp.w #13,d0
 bne .out
 bra .placed			; (the left word: d6 = 0)
.sedge:
 addq.l #1,ft_sclips
 cmp.w #-2,d0
 beq.s .s_2
 cmp.w #-1,d0
 beq.s .s_1
 cmp.w #12,d0
 beq.s .s12
 cmp.w #13,d0
 bne .out
 move.l #$ffff0000,ft_m12	; (chunks 13 .. 15: the first word)
 clr.w ft_m3
 moveq #4,d1			; (damage: chunk 13)
 moveq #0,d3
 bra.s .sclip
.s12:
 move.l #-1,ft_m12		; (chunks 12 .. 14: the first two)
 clr.w ft_m3
 moveq #8,d1
 moveq #0,d3
 bra.s .sclip
.s_1:
 move.l #$0000ffff,ft_m12	; (chunks -1 .. 1: the last two)
 move.w #-1,ft_m3
 moveq #8,d1
 moveq #8,d3
 bra.s .sclip
.s_2:
 clr.l ft_m12			; (chunks -2 .. 0: the last one)
 move.w #-1,ft_m3
 moveq #4,d1
 moveq #16,d3
.sclip:
 moveq #3,d4
 moveq #0,d6
 move.w d0,obj_chunk
 lsl.w #3,d0
 move.w front_y,d2
 add.w cur_top,d2
 ext.l d2
 lsl.l #8,d2
 add.l ring_addr,d2
 ext.l d0
 add.l d0,d2
 add.l #GAME_X,d2
 move.l d2,obj_addr
 tst.b front_nodmg
 bne .no_dmg
 add.l d3,d2			; (the damage: the chunks inside)
 move.w d1,d3
 move.w front_y,d0
 moveq #16,d1
 bsr add_damage
 add.l #16*STRIDE,d2
 add.w #16,d0
 bsr add_damage
 bra .no_dmg

; ---- front-follow: the sea pass -----------------------------------------------------------------------------------------
; Every front cell of the window that is not fully opaque gets the back layer where it is transparent.  The back layer
; is in the same columns (no horizontal front scroll): window line y of a cell shows back map line bx + 255 - y; a cell
; spans two back tiles, split at its line n1 (the lines of the first: its lines tb .. 31).
sea_pass:
 move.w #2,BLT_SRC_XINC.w
 move.w #8,BLT_DST_XINC.w
 move.w #$0203,BLT_HOP_OP.w
 move.w #$ffff,BLT_END2.w
 clr.b BLT_SKEW.w
 lea BLT_SRC_ADDR.w,a3
 lea BLT_DST_ADDR.w,a4
 lea BLT_COUNT+2.w,a5
 lea BLT_CTRL.w,a6
 move.w cur_fx,d1
 move.w d1,d0
 and.w #31,d0
 add.w #224,d0
 move.w d0,front_y		; (as draw_front)
 lsr.w #5,d1
 move.w d1,front_col
 moveq #8,d7
.column:
 cmp.w #-32,front_y
 ble .done
 moveq #0,d6			; row
.row:
 moveq #0,d0
 move.w front_col,d0
 and.w #2047,d0
 lsl.w #3,d0
 add.w d6,d0
 lsl.l #2,d0
 lea front_map,a0
 move.l (a0,d0.l),d0
 bmi .next			; (fully opaque)
 movem.l d6-d7,-(sp)
 move.l d0,-(sp)
 ; the two back tiles: Mb = bx + 255 - y (the cell's first line), tb = 31 - (Mb & 31), n1 = 32 - tb
 move.w cur_bx,d2
 add.w #255,d2
 sub.w front_y,d2
 moveq #31,d3
 and.w d2,d3
 eor.w #31,d3			; tb
 moveq #32,d0
 sub.w d3,d0
 move.w d0,sea_n1
 lsl.w #4,d3			; (16 bytes a line)
 lsr.w #5,d2			; the back column
 move.w d2,d4
 lsl.w #4,d2
 add.w d6,d2
 add.w d6,d2			; (back_map + column * 16 + row * 2)
 lea back_map,a1
 moveq #0,d0
 move.w (a1,d2.w),d0
 moveq #9,d1
 lsl.l d1,d0
 add.l #back_tiles,d0
 add.l d3,d0
 move.l d0,sea_src1
 subq.w #1,d4
 and.w #2047,d4
 lsl.w #4,d4
 add.w d6,d4
 add.w d6,d4
 moveq #0,d0
 move.w (a1,d4.w),d0
 lsl.l d1,d0
 add.l #back_tiles,d0
 move.l d0,sea_src2
 ; the cell's place: chunk 2r - 1, row 0 and 7 one chunk only
 move.w d6,d0
 add.w d0,d0
 subq.w #1,d0			; the first chunk
 moveq #2,d4			; chunks
 moveq #0,d5			; (source offset in a line: 0, or 8 for the right chunk)
 tst.w d6
 bne.s .r7
 moveq #0,d0
 moveq #1,d4
 moveq #8,d5
 bra.s .placed
.r7:
 cmp.w #7,d6
 bne.s .placed
 moveq #1,d4
.placed:
 move.w d4,sea_chunks
 move.w d5,sea_soff
 lsl.w #3,d0
 move.w front_y,d2
 add.w cur_top,d2
 ext.l d2
 lsl.l #8,d2
 add.l ring_addr,d2
 ext.l d0
 add.l d0,d2
 add.l #GAME_X,d2
 move.l d2,obj_addr
 move.l (sp)+,d0
 bne.s .mixed
 bsr sea_blank
 bra.s .cell_done
.mixed:
 lea front_tiles-1,a0
 add.l d0,a0
 bsr sea_mixed
.cell_done:
 movem.l (sp)+,d6-d7
.next:
 addq.w #1,d6
 cmp.w #8,d6
 blo .row
 addq.w #1,front_col
 sub.w #32,front_y
 dbf d7,.column
.done:
 rts

; a blank front cell: the back layer's lines, plain copies (the cell's lines 0 .. n1 - 1 from sea_src1, the rest from
; sea_src2), whole chunks
sea_blank:
 move.w sea_chunks,d4
 lsl.w #2,d4			; words a line
 move.w d4,BLT_COUNT.w
 move.w #2,BLT_DST_XINC.w
 move.w #$ffff,BLT_END1.w
 move.w #$ffff,BLT_END2.w	; (sea_mixed sets it)
 move.w #$ffff,BLT_END3.w
 moveq #18,d0
 sub.w d4,d0
 sub.w d4,d0
 move.w d0,BLT_SRC_YINC.w	; 16 - 2 * (words - 1)
 move.w #STRIDE+2,d0
 sub.w d4,d0
 sub.w d4,d0
 move.w d0,BLT_DST_YINC.w	; STRIDE - 2 * (words - 1)
 move.l sea_src1,a2
 add.w sea_soff,a2
 move.l obj_addr,d2
 move.w sea_n1,d1
 move.l a2,(a3)
 move.l d2,(a4)
 move.w d1,(a5)
 bsr blit_go
 moveq #32,d0
 sub.w d1,d0			; the lines of the second tile
 beq.s .one
 ext.l d1
 lsl.l #8,d1
 add.l d1,d2
 move.l sea_src2,a2
 add.w sea_soff,a2
 move.l a2,(a3)
 move.l d2,(a4)
 move.w d0,(a5)
 bsr blit_go
.one:
 move.w #8,BLT_DST_XINC.w	; (the pass's constant)
 rts

; a0 = a mixed front cell's baked tile: its sea runs (the lines with transparent pixels, the masks inverted).  The back
; tiles' lines are chunks of 4 plane words, as the screen's: a run is one Blitter call per chunk (X count = the 4 plane
; words, the three end masks the chunk's), split at the back tiles' border.
sea_mixed:
 moveq #0,d0
 move.w 512(a0),d0
 lea (a0,d0.l),a1		; the sea's runs
 move.w #4,BLT_COUNT.w
 move.w #2,BLT_DST_XINC.w
 move.w #10,BLT_SRC_YINC.w	; (to the next line: 16 - 6)
 move.w #STRIDE-6,BLT_DST_YINC.w
.run:
 move.w (a1)+,d1		; lines
 beq .out
 move.w (a1)+,d0		; first line * 16
 move.w (a1)+,d2		; first line * 256
 move.w (a1)+,run_m0		; masks
 move.w (a1)+,run_m1
 ext.l d2
 add.l obj_addr,d2		; the run's first line
 lsr.w #4,d0			; its first line in the cell
 move.w d1,d3
 add.w d0,d3			; its end
 move.w sea_n1,d6
 cmp.w d6,d0
 bhs.s .second			; (all in the second back tile)
 cmp.w d6,d3
 bls.s .first			; (all in the first)
 sub.w d0,d6			; split: the lines in the first tile
 sub.w d6,d1			; (the rest)
 move.w d1,-(sp)
 move.w d6,d1
 lsl.w #4,d0
 move.l sea_src1,a2
 add.w d0,a2
 move.l d2,-(sp)
 bsr.s .chunks
 move.l (sp)+,d2
 move.w (sp)+,d1
 ext.l d6
 lsl.l #8,d6
 add.l d6,d2
 move.l sea_src2,a2
 bsr.s .chunks
 bra.s .run
.first:
 lsl.w #4,d0
 move.l sea_src1,a2
 add.w d0,a2
 bsr.s .chunks
 bra.s .run
.second:
 sub.w d6,d0			; the line in the second tile
 lsl.w #4,d0
 move.l sea_src2,a2
 add.w d0,a2
 bsr.s .chunks
 bra .run
.out:
 move.w #8,BLT_DST_XINC.w	; (the pass's constants)
 rts
; a2 = the back tile's line (chunk 0), d2 = the run's first destination line (the cell's first drawn chunk), d1 = lines
.chunks:
 cmp.w #1,sea_chunks
 beq.s .one
 move.w run_m0,d3
 bsr.s .blit
 addq.l #8,a2
 addq.l #8,d2
 move.w run_m1,d3
 bsr.s .blit
 subq.l #8,a2
 subq.l #8,d2
 rts
.one:
 move.w run_m0,d3
 tst.w sea_soff
 beq.s .blit			; (row 7: the left chunk)
 move.w run_m1,d3		; (row 0: the right chunk)
 addq.l #8,a2
 bsr.s .blit
 subq.l #8,a2
 rts
; d3 = the chunk's mask (transparent pixels of the front), a2 = source, d2 = destination, d1 = lines
.blit:
 tst.w d3
 beq.s .none			; (the front is opaque there in all of the run)
 move.w d3,BLT_END1.w
 move.w d3,BLT_END2.w
 move.w d3,BLT_END3.w
 move.l a2,(a3)
 move.l d2,(a4)
 move.w d1,(a5)
 bsr blit_go
.none:
 rts

; front-follow: the front cells over the sprites of colours 10 and 11 again (masked, no damage: the twin lines hold them)
front_over_behind:
 lea spr_behind,a0
 cmp.l spr_behind_end,a0
 bhs .out
 st front_nodmg
 move.w #2,BLT_SRC_XINC.w	; (draw_front's constants)
 move.w #8,BLT_DST_XINC.w
 move.w #$0203,BLT_HOP_OP.w
 move.w #$ffff,BLT_END2.w
 lea BLT_SRC_ADDR.w,a3
 lea BLT_DST_ADDR.w,a4
 lea BLT_COUNT+2.w,a5
 lea BLT_CTRL.w,a6
.sprite:
 move.l a0,spr_ptr
 movem.w (a0),d0-d1/d3-d4	; (code, colour, window line, window x)
 ; the front cells under it: the rows of window x and x + 15, the map columns of window lines y and y + 15
 move.w d3,ob_y
 move.w d4,ob_x
 moveq #0,d6
.corner:
 move.w ob_y,d3
 btst #0,d6
 beq.s .cy
 add.w #15,d3
.cy:
 move.w ob_x,d4
 btst #1,d6
 beq.s .cx
 add.w #15,d4
.cx:
 add.w #16,d4			; raw y
 bmi .outside
 cmp.w #256,d4
 bge .outside
 lsr.w #5,d4			; the map row
 move.w cur_fx,d2
 add.w #255,d2
 sub.w d3,d2			; the front map line
 move.w d2,d5
 lsr.w #5,d2			; the map column
 ; its first window line: y - (31 - (line & 31)); a cell starting above line -31 or below 255 is not visible (and would
 ; reach beyond the band)
 and.w #31,d5
 eor.w #31,d5
 sub.w d5,d3
 cmp.w #-31,d3
 blt .outside
 cmp.w #255,d3
 bgt .outside
 ; not the same cell as an earlier corner of this sprite
 move.w d6,d0
 beq.s .new
 lea ob_cells,a1
 subq.w #1,d0
.seen:
 cmp.w (a1)+,d2
 bne.s .other
 cmp.w (a1),d4
 beq.s .skip
.other:
 addq.l #2,a1
 dbf d0,.seen
.new:
 move.w d6,d0
 lsl.w #2,d0
 lea ob_cells,a1
 move.w d2,(a1,d0.w)
 move.w d4,2(a1,d0.w)
 moveq #0,d0
 move.w d2,d0
 and.w #2047,d0
 lsl.w #3,d0
 add.w d4,d0
 lsl.l #2,d0
 lea front_map,a1
 move.l (a1,d0.l),d0
 beq.s .skip
 bclr #31,d0
 sne front_full
 lea front_tiles-1,a1
 add.l d0,a1
 move.w d3,front_y
 lsl.w #5,d4
 sub.w #16,d4
 move.w d4,front_x
 movem.l d6/a0,-(sp)
 move.l a1,a0
 bsr front_tile
 movem.l (sp)+,d6/a0
 bra.s .skip
.outside:
 move.w d6,d0			; (no cell: an entry that matches none)
 lsl.w #2,d0
 lea ob_cells,a1
 move.w #-1,(a1,d0.w)
 move.w #-1,2(a1,d0.w)
.skip:
 addq.w #1,d6
 cmp.w #4,d6
 blo .corner
 move.l spr_ptr,a0
 addq.l #8,a0
 cmp.l spr_behind_end,a0
 blo .sprite
 sf front_nodmg
.out:
 rts

; ---- sprites ----------------------------------------------------------------------------------------------------------
; The 128 entries of the buffered list (g_sprites: code, attribute, y, x), the last first (the earlier ones win).
; Attribute: bits 5-7 code bits 8-10, bit 4 x bit 8 (subtracted), bits 0-3 colour.  Window x = y - 16, window line =
; 240 - x.  sprite_lists sorts the visible entries into spr_behind (colours 10 and 11: behind the front layer) and
; spr_front (the others), in drawing order: (code, colour, window line, window x) words.
sprite_lists:
 lea g_sprites+128*4,a0
 lea spr_behind,a1
 lea spr_front,a2
 moveq #127,d7
.entry:
 subq.l #4,a0
 moveq #0,d4
 move.b 2(a0),d4		; y: window x + 16
 beq.s .next			; (window x -16: outside)
 moveq #0,d3
 move.b 3(a0),d3
 move.b 1(a0),d1
 btst #4,d1
 beq.s .positive
 cmp.b #240,d3			; (x - 256: visible from x - 256 > -16 on)
 bls.s .next
 sub.w #256,d3
.positive:
 neg.w d3
 add.w #240,d3			; window line
 sub.w #16,d4			; window x
 moveq #0,d0
 move.b (a0),d0
 moveq #0,d2
 move.b d1,d2
 and.w #$e0,d2
 lsl.w #3,d2
 or.w d2,d0			; code
 and.w #15,d1			; colour
 cmp.b #10,d1
 beq.s .behind
 cmp.b #11,d1
 beq.s .behind
 movem.w d0-d1/d3-d4,(a2)
 addq.l #8,a2
 bra.s .next
.behind:
 movem.w d0-d1/d3-d4,(a1)
 addq.l #8,a1
.next:
 dbf d7,.entry
 move.l a1,spr_behind_end
 move.l a2,spr_front_end
 rts

; a0 = a list, a1 = its end: the sprites in it
draw_sprites:
 bra.s .test
.sprite:
 movem.w (a0)+,d0-d1/d3-d4
 move.l a0,spr_ptr
 move.l a1,spr_end
 move.w d3,dest_y
 move.w d4,dest_x
 move.w d0,spr_code
 bsr sprite_get
 bsr sprite_part
 move.l spr_ptr,a0
 move.l spr_end,a1
.test:
 cmp.l a1,a0
 blo.s .sprite
 rts

; d0 = code, d1 = colour: a1 = the baked sprite (16 lines in blit order of 4 plane words), from the cache or baked
; now (the pool rolls over: the cache is cleared then).
sprite_get:
 move.w d0,d3
 lsl.w #4,d3
 or.w d1,d3			; tag = code * 16 + colour
 move.w d3,d5
 lsr.w #4,d5
 eor.w d3,d5
 and.w #$fff,d5
 lsl.w #3,d5
 lea spr_cache,a1
 add.w d5,a1
 move.w pool_epoch,d2
 cmp.w 2(a1),d2
 bne.s .bake
 cmp.w (a1),d3
 bne.s .bake
 move.l 4(a1),a1
 rts
.bake:
 movem.l d0-d7/a0/a2-a6,-(sp)
 addq.l #1,cache_misses
 move.l pool_ptr,a2
 cmp.l #pool+POOL_SIZE-128,a2
 blo.s .room
 bsr cache_clear
 move.l pool_ptr,a2
.room:
 move.w d3,(a1)
 move.w pool_epoch,2(a1)
 move.l a2,4(a1)
 lea 128(a2),a3
 move.l a3,pool_ptr
 moveq #0,d2
 move.w d0,d2
 lsl.l #7,d2			; (128 bytes a sprite: 16 lines of 8 bytes)
 lea spr_pix,a0
 add.l d2,a0
 lea spr_cmap,a3
 lsl.w #4,d1
 add.w d1,a3			; the colour's 16 pens
 moveq #15,d7
.line:
 moveq #0,d3
 moveq #0,d4
 moveq #0,d5
 moveq #0,d6
 moveq #7,d1
.pair:
 move.b (a0)+,d0
 move.w d0,d2
 lsr.b #4,d2
 bsr.s .pixel
 move.b d0,d2
 bsr.s .pixel
 dbf d1,.pair
 movem.w d3-d6,(a2)
 addq.l #8,a2
 dbf d7,.line
 movem.l (sp)+,d0-d7/a0/a2-a6
 move.l 4(a1),a1
 rts
; d2 (low nibble) = a pen: one more pixel into the plane words d3-d6
.pixel:
 and.w #15,d2
 move.b (a3,d2.w),d2
 add.w d3,d3
 add.w d4,d4
 add.w d5,d5
 add.w d6,d6
 lsr.b #1,d2
 bcc.s .p1
 addq.w #1,d3
.p1:
 lsr.b #1,d2
 bcc.s .p2
 addq.w #1,d4
.p2:
 lsr.b #1,d2
 bcc.s .p3
 addq.w #1,d5
.p3:
 lsr.b #1,d2
 bcc.s .p4
 addq.w #1,d6
.p4:
 rts

; The pool rolls over: every cached object is stale (the slots carry the epoch they were baked in).
cache_clear:
 move.l #pool,pool_ptr
 addq.w #1,pool_epoch
 rts

; a1 = the baked sprite, spr_code, dest_x / dest_y: the whole part (generated routine, or the generic path at a 64 KB
; boundary of the low word), with its whole damage recorded for the next visit.
sprite_part:
 move.w dest_x,d0
 cmp.w #224-16,d0
 bhi sprite_edge		; (unsigned: left of the window too)
 move.w dest_y,d2
 add.w cur_top,d2
 ext.l d2
 lsl.l #8,d2
 add.l ring_addr,d2
 asr.w #4,d0
 move.w d0,obj_chunk
 lsl.w #3,d0
 ext.l d0
 add.l d0,d2
 add.l #GAME_X,d2
 move.l d2,obj_addr
 moveq #4,d3
 moveq #15,d1
 and.w dest_x,d1
 beq.s .one
 moveq #8,d3
.one:
 move.w dest_y,d0
 moveq #16,d1
 bsr add_damage
 move.w dest_x,d3
 move.w #2,BLT_SRC_XINC.w
 move.w #2,BLT_SRC_YINC.w
 move.w #8,BLT_DST_XINC.w
 move.w #$ffff,BLT_END2.w
 move.w #$0203,BLT_HOP_OP.w
 move.l a1,BLT_SRC_ADDR.w
 move.l d2,BLT_DST_ADDR.w
 moveq #0,d0
 move.w spr_code,d0
 lsl.l #4,d0
 move.w d3,d1
 and.w #15,d1
 or.w d1,d0
 lsl.l #2,d0
 lea spr_code_tab,a0
 move.l (a0,d0.l),d0		; routine << 20 | stream offset
 beq .out
 move.l d0,d1
 swap d1
 lsr.w #4,d1
 lsl.w #2,d1
 lea spr_routines,a1
 move.l (a1,d1.w),a1
 and.l #$fffff,d0
 lea spr_streams,a0
 add.l d0,a0
 move.w d2,d0
 cmp.w #$efe0,d0
 bhi.s .generic
 movem.l d4-d7/a2-a6,-(sp)
 lea BLT_END1.w,a2
 lea BLT_END3.w,a3
 lea BLT_DST_ADDR+2.w,a4
 lea BLT_COUNT+2.w,a5
 lea BLT_CTRL.w,a6
 move.w #248,d4
 move.w #-264,d5
 moveq #4,d6
 move.w #$c0,d7
 jsr (a1)
 movem.l (sp)+,d4-d7/a2-a6
 bra.s .out
.generic:
 bsr generic_part
.out:
 rts

; sprite_part's sprites left of window x 0 or right of 208 (d0 = dest_x): wholly in the right band, culled; across
; the left or right edge (always shifted), only the inner word (clip_part), and only its damage.
sprite_edge:
 cmp.w #224,d0
 bge .out
 move.w dest_y,d2
 add.w cur_top,d2
 ext.l d2
 lsl.l #8,d2
 add.l ring_addr,d2
 asr.w #4,d0
 move.w d0,obj_chunk
 lsl.w #3,d0
 ext.l d0
 add.l d0,d2
 add.l #GAME_X,d2
 move.l d2,obj_addr
 moveq #2,d5			; (right edge: the first word)
 tst.w dest_x
 bpl.s .right
 moveq #1,d5			; (left edge: the second word)
 addq.l #8,d2
.right:
 moveq #4,d3
 move.w dest_y,d0
 moveq #16,d1
 bsr add_damage
 move.w #2,BLT_SRC_XINC.w
 move.w #2,BLT_SRC_YINC.w
 move.w #$0203,BLT_HOP_OP.w
 move.l a1,BLT_SRC_ADDR.w
 moveq #0,d0
 move.w spr_code,d0
 lsl.l #4,d0
 move.w dest_x,d3
 move.w d3,d1
 and.w #15,d1
 or.w d1,d0
 lsl.l #2,d0
 lea spr_code_tab,a0
 move.l (a0,d0.l),d0		; (routine << 20 |) stream offset
 beq.s .out
 and.l #$fffff,d0
 lea spr_streams,a0
 add.l d0,a0
 bsr clip_part
.out:
 rts

; A shifted sprite across the window's left (d5 = 1) or right (d5 = 2) edge: only its inner word (at d2), one word a
; line.  Right: the first word, (previous source word : this one) >> skew under END1 (the previous word's bits fall
; outside the mask).  Left: the second word, FXSR (this source word : the next) >> skew under the stream's END3 mask;
; the source Y increment 0 makes the two reads a line advance one word.  Masks from the stream (a0), lines from spr_plan.
clip_part:
 addq.l #1,clip_count
 movem.l d2-d5/a1-a2,-(sp)
 move.l d2,a1
 move.w #1,BLT_COUNT.w
 move.w #2,BLT_DST_YINC.w
 move.w d3,d0
 and.w #15,d0
 cmp.w #1,d5
 bne.s .r
 or.b #$80,d0			; FXSR
 clr.w BLT_SRC_YINC.w
.r:
 move.b d0,BLT_SKEW.w
 move.l a0,a2
 moveq #0,d0
 move.w spr_code,d0
 add.w d0,d0			; (codes < 2048)
 lea spr_plan_offsets,a0
 move.w (a0,d0.w),d0		; the plan's offset / 2 (words: tools/assets.py)
 add.l d0,d0
 lea spr_plan,a0
 add.l d0,a0
 moveq #1,d4
.group:
 move.w (a0)+,d1
 beq.s .done
 move.w (a2)+,d0		; END1
 move.w (a2)+,d3		; END3
 cmp.w #1,d5
 bne.s .m
 move.w d3,d0
.m:
 move.w d0,BLT_END1.w
 tst.w d4
 beq.s .rows
 moveq #0,d4
 addq.l #2,a2			; (the control word of the first row)
.rows:
 subq.w #1,d1
.row:
 adda.w (a0)+,a1
 move.l a1,BLT_DST_ADDR.w
 move.w #4,BLT_COUNT+2.w
 move.b #$c0,BLT_CTRL.w
 dbf d1,.row
 bra.s .group
.done:
 move.w #2,BLT_SRC_YINC.w
 movem.l (sp)+,d2-d5/a1-a2
 rts

; Crossing a 64 KB boundary: full addresses; the masks still come from the stream (a0), the lines from spr_plan.
generic_part:
 movem.l d2-d5/a1-a2,-(sp)
 move.l d2,a1
 and.w #15,d3
 bne.s .shifted
 move.w #1,BLT_COUNT.w
 move.w #2,BLT_DST_YINC.w
 clr.b BLT_SKEW.w
 bra.s .plan
.shifted:
 move.w #2,BLT_COUNT.w
 move.w #-6,BLT_DST_YINC.w
 move.b d3,d0
 or.b #NFSR,d0
 move.b d0,BLT_SKEW.w
.plan:
 move.l a0,a2
 moveq #0,d0
 move.w spr_code,d0
 add.w d0,d0			; (codes < 2048)
 lea spr_plan_offsets,a0
 move.w (a0,d0.w),d0		; the plan's offset / 2 (words: tools/assets.py)
 add.l d0,d0
 lea spr_plan,a0
 add.l d0,a0
 moveq #1,d5
.group:
 move.w (a0)+,d1
 beq.s .done
 move.w (a2)+,BLT_END1.w
 tst.w d3
 beq.s .n3
 move.w (a2)+,BLT_END3.w
.n3:
 tst.w d5
 beq.s .rows
 moveq #0,d5
 addq.l #2,a2			; (the control word of the first row)
.rows:
 subq.w #1,d1
.row:
 adda.w (a0)+,a1
 move.l a1,BLT_DST_ADDR.w
 move.w #4,BLT_COUNT+2.w
 move.b #$c0,BLT_CTRL.w
 dbf d1,.row
 bra.s .group
.done:
 movem.l (sp)+,d2-d5/a1-a2
 rts

; ---- characters -------------------------------------------------------------------------------------------------------
; chr_ptr[cell] = the baked character (its routine, see chr_get) of every visible, non-blank cell, or 0.  It changes
; only where the character RAM (D000 codes, D400 attributes) differs from its copy chr_raw (compared as longs in the
; blocks of 32 cells the translated writers marked in chr_blocks, gen.py; and 128 bytes a frame in case a writer is
; missing there, the whole RAM when that finds a change); then
; chr_list (the offset and the routine of each cell) is made again.  The cache's pool rolling over (pool_epoch) frees
; the baked characters: every cell is done again then.
draw_chars:
 move.w pool_epoch,d0
 cmp.w chr_epoch,d0
 beq.s .same_pool
 st chr_full
.same_pool:
 lea Z_CHR,a2
 lea chr_raw,a3
 tst.b chr_full
 beq.s .scan_start
.full:
 clr.b chr_full
 move.w pool_epoch,chr_epoch
 move.w #255,d0
.copy:
 move.l $400(a2),$400(a3)
 move.l (a2)+,(a3)+
 dbf d0,.copy
 moveq #0,d6
.all:
 bsr chr_cell
 addq.w #1,d6
 cmp.w #1024,d6
 blo.s .all
 bra .list
.scan_start:
 sf chr_dirty
 lea chr_blocks,a1		; the blocks of 32 cells the translated writers marked (codes or attributes)
 moveq #0,d5
.block:
 move.b (a1,d5.w),d0
 or.b 32(a1,d5.w),d0
 beq.s .no_block
 clr.b (a1,d5.w)
 clr.b 32(a1,d5.w)
 movem.l d5/a1-a3,-(sp)
 move.w d5,d0
 lsl.w #5,d0
 add.w d0,a2
 add.w d0,a3
 lea $400(a2),a4
 lea $400(a3),a5
 lsl.w #5,d5			; (its first cell)
 moveq #7,d7
.bl:
 cmpm.l (a2)+,(a3)+
 bne.s .bdiff
 cmpm.l (a4)+,(a5)+
 bne.s .bdiff2
 addq.w #4,d5
 dbf d7,.bl
 bra.s .block_done
.bdiff:
 addq.l #4,a4
 addq.l #4,a5
.bdiff2:
 move.l -4(a2),-4(a3)
 move.l -4(a4),-4(a5)
 st chr_dirty
 movem.l d5/d7/a2-a5,-(sp)
 move.w d5,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 movem.l (sp)+,d5/d7/a2-a5
 addq.w #4,d5
 dbf d7,.bl
.block_done:
 movem.l (sp)+,d5/a1-a3
.no_block:
 addq.w #1,d5
 cmp.w #32,d5
 blo .block
 move.w chr_roll,d0		; (and 128 bytes a frame in case a writer is missing in gen.py)
 add.w #128,d0
 and.w #$7ff,d0
 move.w d0,chr_roll
 lea (a2,d0.w),a4
 lea (a3,d0.w),a5
 moveq #128/4-1,d0
.roll:
 cmpm.l (a4)+,(a5)+
 dbne d0,.roll
 beq .scanned
 ifd DEBUG
 addq.w #1,chr_missed
 endc
 lea $400(a2),a4
 lea $400(a3),a5
 move.w #255,d6
.scan:
 cmpm.l (a2)+,(a3)+
 bne.s .diff
 cmpm.l (a4)+,(a5)+
 bne.s .diff2
 dbf d6,.scan
 bra.s .scanned
.diff:
 addq.l #4,a4
 addq.l #4,a5
.diff2:
 move.l -4(a2),-4(a3)
 move.l -4(a4),-4(a5)
 st chr_dirty
 movem.l d6/a2-a5,-(sp)
 move.w #255,d0
 sub.w d6,d0
 lsl.w #2,d0
 move.w d0,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 addq.w #1,d6
 bsr chr_cell
 movem.l (sp)+,d6/a2-a5
 dbf d6,.scan
.scanned:
 move.w pool_epoch,d0		; (the pool rolled over while baking: every cell again)
 cmp.w chr_epoch,d0
 beq.s .same
 lea Z_CHR,a2
 lea chr_raw,a3
 bra .full
.same:
 tst.b chr_dirty
 beq.s .draw
.list:
 lea chr_rows,a3		; (the first and last chunk of each character row: $ff = none)
 moveq #-1,d1
 moveq #15,d0
.no_rows:
 move.l d1,(a3)+
 dbf d0,.no_rows
 lea chr_rows,a3
 lea chr_ptr+2*4*32,a0		; (columns 0 and 1 and 30 and 31 are outside the window)
 lea chr_list,a1
 lea chr_offsets+2*4*32,a2
 moveq #64,d3
 move.w #28*32-1,d0
.gather:
 move.l (a0)+,d1
 beq.s .empty
 move.l (a2),(a1)+
 move.l d1,(a1)+
 move.w d3,d4
 and.w #31,d4
 move.w d3,d5
 lsr.w #5,d5
 subq.w #2,d5
 lsr.w #1,d5
 cmp.b #$ff,(a3,d4.w)
 bne.s .known
 move.b d5,(a3,d4.w)
.known:
 move.b d5,32(a3,d4.w)
.empty:
 addq.l #4,a2
 addq.w #1,d3
 dbf d0,.gather
 move.l a1,chr_list_end
 sf chr_dirty
.draw:
 lea chr_rows,a3		; damage: each character row's chunks
 moveq #0,d6
.row:
 moveq #0,d4
 move.b (a3,d6.w),d4
 cmp.b #$ff,d4
 beq.s .no_row
 moveq #0,d3
 move.b 32(a3,d6.w),d3
 sub.w d4,d3
 addq.w #1,d3
 lsl.w #2,d3			; words a line
 move.w d6,d0
 lsl.w #3,d0
 neg.w d0
 add.w #248,d0			; window line
 move.l draw_base,d2
 move.w d0,d1
 ext.l d1
 lsl.l #8,d1
 add.l d1,d2
 lsl.w #3,d4
 ext.l d4
 add.l d4,d2
 add.l #GAME_X,d2
 moveq #8,d1
 bsr add_damage
.no_row:
 addq.w #1,d6
 cmp.w #32,d6
 blo.s .row
 move.l draw_base,d1
 lea chr_list,a2
 move.l chr_list_end,a3
 bra.s .test
.char:
 move.l (a2)+,a1
 add.l d1,a1
 move.l (a2)+,a0
 jsr (a0)			; (the character's routine: its lines, movep.l; uses d0)
.test:
 cmp.l a3,a2
 blo.s .char
 rts

; d6 = a cell: chr_ptr[cell] = its baked character or 0 (blank or outside the window).  Keeps d6.
chr_cell:
 move.w d6,d4
 add.w d4,d4
 add.w d4,d4
 lea chr_ptr,a0
 clr.l (a0,d4.w)
 move.w d6,d0
 lsr.w #5,d0
 subq.w #2,d0
 cmp.w #28,d0
 bhs.s .out
 lea Z_CHR,a0
 moveq #0,d2
 move.b (a0,d6.w),d2
 moveq #0,d1
 lea $400(a0),a0
 move.b (a0,d6.w),d1
 move.w d1,d3
 and.w #$e0,d3
 lsl.w #3,d3
 or.w d3,d2			; code
 lea chr_blank,a0
 tst.b (a0,d2.w)
 bne.s .out
 and.w #31,d1			; colour
 bsr chr_get
 lea chr_ptr,a0
 move.l a1,(a0,d4.w)
.out:
 rts

; d2 = code, d1 = colour: a1 = the baked character (hashed cache: tag = code * 32 + colour, 4096 slots): a routine
; for a1 = its cell's first line, made when it is baked: per line with pixels, movep.l the plane bytes there (all 8
; opaque) or movep.l / and.l the keep mask / or.l the pixels / movep.l (some opaque).  Uses d0.
CHR_CODE = 8*20+2			; (the longest routine)
chr_get:
 move.w d2,d3
 lsl.w #5,d3
 or.w d1,d3			; tag
 move.w d3,d5
 lsr.w #4,d5
 eor.w d3,d5
 and.w #$fff,d5
 lsl.w #3,d5
 lea chr_cache,a1
 add.w d5,a1
 move.w pool_epoch,d0
 cmp.w 2(a1),d0
 bne.s .bake
 cmp.w (a1),d3
 bne.s .bake
 move.l 4(a1),a1
 rts
.bake:
 movem.l d0-d7/a0/a2-a6,-(sp)
 move.l pool_ptr,a2
 cmp.l #pool+POOL_SIZE-CHR_CODE,a2
 blo.s .room
 bsr cache_clear			; (the caller sees pool_epoch change and does every cell again)
 move.l pool_ptr,a2
.room:
 move.w d3,(a1)
 move.w pool_epoch,2(a1)
 move.l a2,4(a1)
 lea chr_pix,a0
 lsl.w #4,d2
 add.w d2,a0			; (16 bytes a character; d2 < 2048)
 lea chr_cmap,a3
 lsl.w #2,d1
 add.w d1,a3
 moveq #7,d7
 moveq #0,d2			; (the line's offset in the routine: STRIDE a line)
.line:
 move.w (a0)+,d0		; 8 pens of 2 bits
 moveq #0,d3			; opaque
 moveq #0,d4			; the four plane bytes (plane 0 in the top byte)
 moveq #7,d6
.pixel:
 rol.w #2,d0
 moveq #3,d1
 and.w d0,d1
 add.b d3,d3
 tst.w d1
 beq.s .clear
 addq.b #1,d3
.clear:
 move.b (a3,d1.w),d1		; the STE index
 lsl.l #1,d4			; (the 4 bytes: each gets the next bit)
 and.l #$fefefefe,d4
 lsr.b #1,d1
 bcc.s .b0
 bset #24,d4
.b0:
 lsr.b #1,d1
 bcc.s .b1
 bset #16,d4
.b1:
 lsr.b #1,d1
 bcc.s .b2
 bset #8,d4
.b2:
 lsr.b #1,d1
 bcc.s .b3
 bset #0,d4
.b3:
 dbf d6,.pixel
 tst.b d3
 beq.s .next_line		; (no pixel: nothing)
 cmp.b #$ff,d3
 bne.s .some
 move.w #$203c,(a2)+		; move.l #pixels,d0 / movep.l d0,line(a1)
 move.l d4,(a2)+
 move.w #$01c9,(a2)+
 move.w d2,(a2)+
 bra.s .next_line
.some:
 move.b d3,d5			; the keep mask in each byte, the plane bytes masked
 lsl.w #8,d5
 move.b d3,d5
 move.w d5,d1
 swap d5
 move.w d1,d5
 and.l d5,d4
 not.l d5
 move.w #$0149,(a2)+		; movep.l line(a1),d0 / and.l #keep,d0 / or.l #pixels,d0 / movep.l d0,line(a1)
 move.w d2,(a2)+
 move.w #$0280,(a2)+
 move.l d5,(a2)+
 move.w #$0080,(a2)+
 move.l d4,(a2)+
 move.w #$01c9,(a2)+
 move.w d2,(a2)+
.next_line:
 add.w #STRIDE,d2
 dbf d7,.line
 move.w #$4e75,(a2)+		; rts
 move.l a2,pool_ptr
 movem.l (sp)+,d0-d7/a0/a2-a6
 move.l 4(a1),a1
 rts

 include "spr_code.s"
 section data,data
ste_pal: incbin "palette.bin"
black_pal: dcb.w 16,0
zero_line: dcb.b 16,0
back_tiles: incbin "back_tiles.bin"
back_map: incbin "back_map.bin"
front_tiles: incbin "front_tiles.bin"
 even
front_map: incbin "front_map.bin"
spr_pix: incbin "spr_pix.bin"
spr_cmap: incbin "spr_cmap.bin"
chr_pix: incbin "chr_pix.bin"
chr_cmap: incbin "chr_cmap.bin"
chr_blank: incbin "chr_blank.bin"
spr_plan_offsets: incbin "spr_plan_offsets.bin"
spr_plan: incbin "spr_plan.bin"
 section bss,bss
POOL_SIZE = $18000
spr_cache: ds.l 2*4096
chr_cache: ds.l 2*4096
pool_ptr: ds.l 1
pool: ds.b POOL_SIZE
cache_misses: ds.l 1
ft_m12: ds.l 1				; (front_tile, shifted: the end mask clips of words 0, 1 and 2)
ft_m3: ds.w 1
ft_uclips: ds.l 1			; (front tiles across an edge or outside: unshifted, shifted)
ft_sclips: ds.l 1
clip_count: ds.l 1			; (sprites drawn clipped at the window's edges)
pool_epoch: ds.w 1
chr_epoch: ds.w 1
chr_roll: ds.w 1
chr_missed: ds.w 1
chr_full: ds.b 1
chr_blocks: ds.b 64
chr_dirty: ds.b 1
cur_back: ds.b 1
cover_ok: ds.b 1
cur_ff: ds.b 1
top_wrapped: ds.b 1
front_nodmg: ds.b 1
front_full: ds.b 1
frame_ready: ds.b 1
 even
chr_list_end: ds.l 1
chr_raw: ds.b 2048
chr_ptr: ds.l 1024
chr_offsets: ds.l 1024
chr_list: ds.l 2*28*32
chr_rows: ds.b 64
ring_valid: ds.b 4
ring_back: ds.b 4
ring_mode: ds.b 4
ring_top: ds.w 3
ring_bx: ds.w 3
ring_fy: ds.w 3
cover_fx: ds.w 1
cover_fy: ds.w 1
ring_off2: ds.w 1
ring_addr: ds.l 1
back_ptrs: ds.l 8
front_buf: ds.b 8*16
cur_bx: ds.w 1
cur_fx: ds.w 1
old_top: ds.w 1
sea_n1: ds.w 1
sea_chunks: ds.w 1
sea_soff: ds.w 1
sea_src1: ds.l 1
sea_src2: ds.l 1
ob_x: ds.w 1
ob_y: ds.w 1
ob_cells: ds.w 8
run_m0: ds.w 1
run_m1: ds.w 1
cur_top: ds.w 1
scroll_d: ds.w 1
front_x: ds.w 1
front_xs: ds.w 8
mode_cnt_col: ds.w 1
mode_cnt: ds.w 2
front_y: ds.w 1
front_col: ds.w 1
obj_chunk: ds.w 1
obj_dst: ds.w 1
line_syinc: ds.w 1
line_dyinc: ds.w 1
run_syinc: ds.w 1
run_dyinc: ds.w 1
line_mode: ds.b 1
 even
obj_addr: ds.l 1
dmg_start: ds.l 1
dmg_ptr: ds.l 1
ring_dmg_end: ds.l 3
ring_dmg: ds.b 3*DMG_MAX*12
spr_ptr: ds.l 1
spr_end: ds.l 1
spr_behind_end: ds.l 1
spr_front_end: ds.l 1
spr_behind: ds.w 4*128
spr_front: ds.w 4*128
spr_code: ds.w 1
dest_x: ds.w 1
dest_y: ds.w 1
draw_idx: ds.w 1
shown_idx: ds.w 1
prev_idx: ds.w 1
ring_base: ds.l 3
draw_base: ds.l 1
flip_addr: ds.l 1
shown_pal: ds.w 16
; screen_area: 3*RING_SIZE+256 bytes, in 1943.s (its first part in the data section)
 section text,code
