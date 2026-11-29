; Lady Bug's picture on the STE (included by ladybug.s), after Mr. Do!'s renderer (games/mrdo/src/render.s).
;
; The arcade's screen is turned as MAME's ROT270 turns it (tools/assets.py): the picture is 192 x 240, picture pixel
; (X, Y) the raw pixel (x = 247 - Y, y = 32 + X), centred in the 320-pixel screen: black side bands of 64 pixels (four
; 16-pixel groups: the picture's edges lie on group boundaries), borders open (engine/rt/borders.s, PIC_TOP 18,
; PIC_LINES 240).  One palette (lb_pal: 16 fitted colours, every pen mapped to one).
;
; Buffers of BL lines x 160 bytes: buffer line = GUARD + Y (picture line 0 at GUARD; the display starts PIC_TOP lines
; above it), screen x = 64 + X.  The lines above and below the picture are guard lines for whole sprites (a sprite's
; picture Y is -23 .. 247).  Three display buffers and a clean screen.
;
; Tiles: raw cell (tx, ty) (video RAM offset ty * 32 + tx: the code at $D000, the colour at $D400) is the picture's 8 x
; 8 cell at X = 8 ty - 32, Y = 240 - 8 tx (ty 4-27, tx 1-30 shown): a byte of each plane in its 16-pixel group.  The
; one layer has no transparent pixel on the screen (pen 0 shows the bitmap's pen 0, black).  Its per-row scroll
; registers (the codes of rows 0-3, columns 0-7) stay 0 in Lady Bug (tools/render_test.py checks): not drawn.  A
; changed video RAM cell (the writers' cell_list, compared with vcopy) is converted (tile_conv: the colour's four pens
; from sel_tab, long operations on lb_tiles' rows) into the clean screen with movep.l and listed for each display
; buffer.  A buffer is brought to the new picture from the clean screen: its last sprites' rectangles (short HOG
; Blitter copies), its listed cells (movep.l); then the sprites are drawn over everything and the buffer is published
; for the next VBL.
;
; Sprites ($7000-$73FF, ladybug_video_device::draw_sprites): the blocks $380 down to $080 (64 bytes each, the coarse y
; = block offset / 4), in a block the entries before the first with byte 0 = 0, the last first (entry 0 on top); an
; entry (abccdddd: shown, 16 x 16, flip x, flip y, fine y; the code; bank (bit 4: code bit 8), colour; x).  A 16 x 16
; sprite (image code >> 2) is the picture square at X = ypos - 40, Y = 232 - x; an 8 x 8 (image 128 + code) at X =
; ypos - 32, Y = 240 - x, in rows 0-7 and the left 8 pixels of its 16 x 16 box.  The generated code of its shape and
; shift (tools/assets.py sprite_programs, engine/sprite_programs.py: rows grouped by mask, one- or two-word passes as
; stefastbobs2 chooses them, end masks from a stream) draws it from the sprite cache's aligned plane words (baked on
; first use per image, colour and flips); shapes the coverage did not see (every 8 x 8 one), and 64 KB crossings, take
; the row path (draw_cell: a HOG pass a row).  Clipped at the picture's group-aligned left and right edges (AGENTS.md:
; the inner word only), culled wholly outside; top and bottom: whole into the guard lines.

	ifnd REN_GEN
REN_GEN = 1				; 1: the generated shape code (tools/assets.py sprite_programs)
	endc
GUARD = 24				; buffer lines above the picture
BL = 284				; buffer lines: GUARD, the picture's 240, 20 guard lines
LB = 160
BUFSZ = BL*LB
NBUF = 3
PIC0 = GUARD*LB				; the picture's line 0 in a buffer
VIEW = (GUARD-PIC_TOP)*LB		; the video base's offset in a buffer
LEFT = 64				; the picture's left edge (screen x)
PICW = 192
NKEYS = 640*64				; the cache keys: image << 6 | colour << 2 | flips
SC_SLOTS = 1024				; sprite cache slots
SC_SIZE = 8+2+16*6+16*8+16*8		; the shape record, the aligned plane words' address, n, (row * 160, mask << 16) a row, the 4 plane words a row (the row path), the same aligned (the generated code)
DMG_MAX = 64*2				; the entries a picture (the blocks hold up to 13 x 16)

B_HT = $ffff8a00
B_SXI = $ffff8a20
B_SYI = $ffff8a22
B_SRC = $ffff8a24
B_END1 = $ffff8a28
B_END2 = $ffff8a2a
B_END3 = $ffff8a2c
B_DXI = $ffff8a2e
B_DYI = $ffff8a30
B_DST = $ffff8a32
B_XC = $ffff8a36
B_YC = $ffff8a38
B_HOP = $ffff8a3a
B_OP = $ffff8a3b
B_CTRL = $ffff8a3c
B_SKEW = $ffff8a3d
FXSR = $80
NFSR = $40
SPR_RAM = G_Z80+$7000

	section text,code

; ======================================================================================================================
; init_render: the buffers black, the caches empty, the palettes, the tables
; ======================================================================================================================
init_render:
	lea	buffers,a0
	move.l	#(NBUF+1)*BUFSZ/16-1,d0
.clr:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.clr
	lea	buffers,a0
	lea	buf_base,a1
	moveq	#NBUF,d0		; (buffers 0-2, then the clean screen)
.bb:	move.l	a0,(a1)+
	add.l	#BUFSZ,a0
	dbf	d0,.bb
	clr.w	shown_idx
	move.w	#-1,prev_idx
	clr.b	frame_ready
	st	tiles_full
	move.l	#cell_list,cell_ptr
	bsr	cache_flush
	lea	lb_pal,a0		; the palettes: the picture's, black around it
	lea	shown_pal,a1
	lea	black_pal,a2
	moveq	#15,d0
.pal:	move.w	(a0)+,(a1)+
	clr.w	(a2)+
	dbf	d0,.pal
	; the cells' offsets in a buffer (raw cell ty * 32 + tx; -1: not shown)
	lea	cell_off,a0
	moveq	#0,d1			; ty
.ty:	moveq	#0,d2			; tx
.tx:	moveq	#-1,d0
	cmp.w	#4,d1
	blo.s	.st
	cmp.w	#27,d1
	bhi.s	.st
	cmp.w	#1,d2
	blo.s	.st
	cmp.w	#30,d2
	bhi.s	.st
	move.w	d1,d3			; screen x = 64 + 8 ty - 32
	lsl.w	#3,d3
	add.w	#LEFT-32,d3
	move.w	d3,d4
	lsr.w	#4,d4
	lsl.w	#3,d4			; the group's byte
	btst	#3,d3
	beq.s	.hi
	addq.w	#1,d4			; (the right half: the odd byte)
.hi:	move.w	#240,d0			; picture Y = 240 - 8 tx
	move.w	d2,d3
	lsl.w	#3,d3
	sub.w	d3,d0
	mulu	#LB,d0
	add.l	#PIC0,d0
	ext.l	d4
	add.l	d4,d0
.st:	move.l	d0,(a0)+
	addq.w	#1,d2
	cmp.w	#32,d2
	bne.s	.tx
	addq.w	#1,d1
	cmp.w	#32,d1
	bne.s	.ty
	lea	line_off,a0		; buffer line L's offset
	moveq	#0,d0
	move.w	#BL-1,d1
.lo:	move.l	d0,(a0)+
	add.l	#LB,d0
	dbf	d1,.lo
	; sel_tab: per colour (0-7) the four pens' plane selections: a long, byte 3 - p $FF when the pen's STE colour has
	; bit p (movep order: plane 0 in the high byte); pen 0 is transparent: the bitmap's pen 0 (lb_cpen's first)
	lea	sel_tab,a0
	moveq	#0,d1			; the colour
.sl:	moveq	#0,d2			; the pen
.sp:	moveq	#0,d3
	move.w	d1,d4
	lsl.w	#2,d4
	add.w	d2,d4
	tst.w	d2
	bne.s	.sq
	moveq	#0,d4
.sq:	lea	lb_cpen,a1
	move.b	(a1,d4.w),d3		; its STE colour
	moveq	#0,d5
	moveq	#0,d4			; the plane
.sb:	lsl.l	#8,d5
	btst	d4,d3
	beq.s	.sn
	move.b	#$FF,d5
.sn:	addq.w	#1,d4
	cmp.w	#4,d4
	bne.s	.sb
	move.l	d5,(a0)+
	addq.w	#1,d2
	cmp.w	#4,d2
	bne.s	.sp
	addq.w	#1,d1
	cmp.w	#8,d1
	bne.s	.sl
	; the video base: buffer 0
	move.l	buf_base,d0
	add.l	#VIEW,d0
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	rts

cache_flush:
	lea	sc_index,a0
	move.w	#NKEYS/4-1,d0
.c:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	dbf	d0,.c
	clr.w	sc_used
	rts

; ======================================================================================================================
; vbl_video: the published buffer shown from the next frame on (the video base is read at the frame's start)
; ======================================================================================================================
vbl_video:
	movem.l	d0-d1/a0,-(sp)
	move.w	shown_idx,prev_idx
	moveq	#0,d1
	move.b	frame_ready,d1
	beq.s	.out
	clr.b	frame_ready
	subq.w	#1,d1
	move.w	d1,shown_idx
	add.w	d1,d1
	add.w	d1,d1
	lea	buf_base,a0
	move.l	(a0,d1.w),d0
	add.l	#VIEW,d0
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	addq.w	#1,pic_shown
.out:	movem.l	(sp)+,d0-d1/a0
	rts

; ======================================================================================================================
; render_frame: the tiles into the clean screen, then a free buffer brought to the arcade frame's picture and published
; ======================================================================================================================
render_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	render_tiles
.snap:	move.w	shown_idx,d1		; a buffer neither shown, nor scanned out once more, nor waiting
	move.w	prev_idx,d2
	moveq	#0,d3
	move.b	frame_ready,d3
	cmp.w	shown_idx,d1
	bne.s	.snap
	subq.w	#1,d3
	moveq	#0,d0
.pick:	cmp.w	d1,d0
	beq.s	.nx
	cmp.w	d2,d0
	beq.s	.nx
	cmp.w	d3,d0
	bne.s	.got
.nx:	addq.w	#1,d0
	cmp.w	#NBUF,d0
	blo.s	.pick
	moveq	#0,d0			; (cannot happen: three buffers, at most two in use)
.got:	move.w	d0,draw_idx
	add.w	d0,d0
	add.w	d0,d0
	lea	buf_base,a0
	move.l	(a0,d0.w),draw_base
	bsr	restore_damage
	bsr	copy_cells
	bsr	draw_sprites
	move.w	draw_idx,d0
	addq.b	#1,d0
	move.b	d0,frame_ready
	addq.w	#1,pic_count
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ----------------------------------------------------------------------------------------------------------------------
; render_tiles: the written cells (cell_list: the video RAM offset & $3FF) against vcopy; a changed one converted into
; the clean screen and listed for the display buffers.  The first time, and after a block copy: every cell.
; ----------------------------------------------------------------------------------------------------------------------
render_tiles:
	tst.b	tiles_full
	bne	.full
	tst.b	tiles_all
	bne	.full
	move.l	cell_ptr,a4
	lea	cell_list,a3
	cmp.l	a3,a4
	beq.s	.out
	move.l	a3,cell_ptr
.cell:	move.w	(a3)+,d6		; a written cell
	lea	cell_dirty,a2
	clr.b	(a2,d6.w)
	lea	Z_RAM+$D000,a0
	add.w	d6,a0
	lea	vcopy,a1
	add.w	d6,a1			; (its copy: the code, the colour at +$400)
	move.b	(a0),d1			; the code
	move.b	$400(a0),d0		; the colour
	cmp.b	(a1),d1
	bne.s	.ch
	cmp.b	$400(a1),d0
	beq.s	.same
.ch:	move.b	d1,(a1)
	move.b	d0,$400(a1)
	movem.l	a3-a4,-(sp)
	bsr	cell_draw
	movem.l	(sp)+,a3-a4
.same:	cmp.l	a4,a3
	blo.s	.cell
.out:	rts
.full:	sf	tiles_full
	sf	tiles_all
	lea	cell_dirty,a0		; (the list emptied)
	move.w	#1024/4-1,d0
.cd:	clr.l	(a0)+
	dbf	d0,.cd
	move.l	#cell_list,cell_ptr
	moveq	#0,d6
.fc:	lea	Z_RAM+$D000,a0
	add.w	d6,a0
	lea	vcopy,a1
	add.w	d6,a1
	move.b	(a0),d1
	move.b	$400(a0),d0
	move.b	d1,(a1)
	move.b	d0,$400(a1)
	move.w	d6,-(sp)
	bsr	cell_draw
	move.w	(sp)+,d6
	addq.w	#1,d6
	cmp.w	#1024,d6
	blo.s	.fc
	rts

; tile_conv: a0 = a character's 8 rows (lb_tiles), a1 = its colour's 4 selections (sel_tab), a2 = 8 longs out: a row's
; four plane bytes (movep order).  d0-d7 used.
tile_conv:
	movem.l	(a1),d4-d7		; S0-S3
	rept	8
	move.l	(a0)+,d0		; the pens' bit 0 (in each byte)
	move.l	(a0)+,d1		; bit 1
	move.l	d0,d2
	and.l	d1,d2
	and.l	d7,d2			; pen 3
	move.l	d1,d3
	not.l	d3
	and.l	d0,d3
	and.l	d5,d3			; pen 1
	or.l	d3,d2
	move.l	d0,d3
	not.l	d3
	and.l	d1,d3
	and.l	d6,d3			; pen 2
	or.l	d3,d2
	move.l	d0,d3
	or.l	d1,d3
	not.l	d3
	and.l	d4,d3			; pen 0
	or.l	d3,d2
	move.l	d2,(a2)+
	endr
	rts

; cell_draw: d6.w = the cell (ty * 32 + tx), d0.b its colour byte, d1.b its code: when shown, converted into the clean
; screen and listed for each display buffer.  d0-d7 a0-a2 used (d6 kept).
cell_draw:
	move.w	d6,d2
	add.w	d2,d2
	add.w	d2,d2
	lea	cell_off,a0
	move.l	(a0,d2.w),d7
	bmi	.out
	moveq	#0,d2			; the character: the code, + 256 for colour bit 3
	move.b	d1,d2
	btst	#3,d0
	beq.s	.c8
	add.w	#256,d2
.c8:	lsl.l	#6,d2			; (64 bytes a character)
	lea	lb_tiles,a0
	add.l	d2,a0
	moveq	#7,d3
	and.w	d0,d3
	lsl.w	#4,d3
	lea	sel_tab,a1
	add.w	d3,a1
	lea	conv_out,a2
	movem.l	d6-d7,-(sp)
	bsr	tile_conv
	movem.l	(sp)+,d6-d7
	move.l	buf_base+NBUF*4,a1
	add.l	d7,a1			; its first byte in the clean screen
	lea	conv_out,a2
	rept	8
	move.l	(a2)+,d0
	movep.l	d0,REPTN*LB(a1)
	endr
	lea	dl_flag,a0		; listed for each display buffer
	lea	dl_n,a1
	lea	dl_list,a2
	moveq	#NBUF-1,d1
.lb:	tst.b	(a0,d6.w)
	bne.s	.nl
	st	(a0,d6.w)
	move.w	(a1),d2
	add.w	d2,d2
	move.w	d6,(a2,d2.w)
	addq.w	#1,(a1)
.nl:	lea	1024(a0),a0
	addq.l	#2,a1
	lea	2048(a2),a2
	dbf	d1,.lb
.out:	rts

; copy_cell: d0.l = the cell's offset; from the clean screen (a2) into the buffer (a3).  d1 / a0 / a1 used.
copy_cell	macro
	lea	(a2,d0.l),a0
	lea	(a3,d0.l),a1
	rept	8
	movep.l	(REPTN*LB)(a0),d1
	movep.l	d1,(REPTN*LB)(a1)
	endr
	endm

; ----------------------------------------------------------------------------------------------------------------------
; copy_cells: the cells listed for the buffer being drawn, from the clean screen
; ----------------------------------------------------------------------------------------------------------------------
copy_cells:
	move.w	draw_idx,d4
	move.w	d4,d5
	add.w	d5,d5
	lea	dl_n,a4
	add.w	d5,a4			; its count
	move.w	(a4),d6
	beq	.out
	clr.w	(a4)
	mulu	#1024,d4
	lea	dl_flag,a5
	add.l	d4,a5			; its flags
	add.l	d4,d4
	lea	dl_list,a6
	add.l	d4,a6			; its list
	move.l	buf_base+NBUF*4,a2
	move.l	draw_base,a3
	lea	cell_off,a4
	subq.w	#1,d6
.c:	move.w	(a6)+,d2
	clr.b	(a5,d2.w)
	add.w	d2,d2
	add.w	d2,d2
	move.l	(a4,d2.w),d0
	copy_cell
	dbf	d6,.c
.out:	rts

; ----------------------------------------------------------------------------------------------------------------------
; restore_damage: the buffer's last sprite rectangles from the clean screen (HOG passes of at most 32 words each; the
; addresses run on)
; ----------------------------------------------------------------------------------------------------------------------
restore_damage:
	move.w	draw_idx,d0
	move.w	d0,d1
	add.w	d1,d1
	lea	dmg_n,a0
	move.w	(a0,d1.w),d7
	beq	.out
	clr.w	(a0,d1.w)
	mulu	#DMG_MAX*8,d0
	lea	dmg_list,a0
	add.l	d0,a0
	move.l	buf_base+NBUF*4,a2
	move.l	draw_base,a3
	move.w	#$0203,B_HOP.w		; source
	moveq	#-1,d0
	move.w	d0,B_END1.w
	move.w	d0,B_END2.w
	move.w	d0,B_END3.w
	move.w	#2,B_SXI.w
	move.w	#2,B_DXI.w
	clr.b	B_SKEW.w
	lea	B_YC.w,a4
	lea	B_CTRL.w,a5
	moveq	#-1,d4			; (the words of the last rectangle)
	subq.w	#1,d7
.r:	move.l	(a0)+,d0		; the offset
	move.w	(a0)+,d1		; the words a line (4 or 8)
	move.w	(a0)+,d5		; the lines
	cmp.w	d1,d4
	beq.s	.same
	move.w	d1,d4
	move.w	d1,B_XC.w
	move.w	#LB+2,d2
	sub.w	d1,d2
	sub.w	d1,d2			; the Y increments
	move.w	d2,B_SYI.w
	move.w	d2,B_DYI.w
	moveq	#32,d3			; the lines a pass: 32 words (~256 bus cycles)
	divu	d1,d3
.same:	lea	(a2,d0.l),a1
	move.l	a1,B_SRC.w
	lea	(a3,d0.l),a1
	move.l	a1,B_DST.w
.p:	move.w	d3,d6			; (HOG passes of at most 32 words; the addresses run on)
	cmp.w	d6,d5
	bge.s	.p4
	move.w	d5,d6
.p4:	move.w	d6,(a4)
	move.b	#$C0,(a5)
	sub.w	d6,d5
	bgt.s	.p
	dbf	d7,.r
.out:	rts

; ======================================================================================================================
; draw_sprites: the blocks $380 down to $080 of the sprite RAM ($7000-$73FF), in each the entries before the first
; with byte 0 = 0, the last first (the order of ladybug_video_device::draw_sprites: the last drawn is on top)
; ======================================================================================================================
draw_sprites:
	move.w	draw_idx,d0
	mulu	#DMG_MAX*8,d0
	lea	dmg_list,a0
	add.l	d0,a0
	move.l	a0,dmg_ptr
	clr.w	spr_n
	move.w	#-1,last_mode
	move.w	#$0203,B_HOP.w
	bsr	held_regs
	move.l	#SPR_RAM+$380,spr_blk
.blk:	move.l	spr_blk,a0
	moveq	#0,d0			; the entries: up to the first with byte 0 = 0
.cnt:	tst.b	(a0,d0.w)
	beq.s	.cn
	addq.w	#4,d0
	cmp.w	#$40,d0
	blo.s	.cnt
.cn:	move.w	d0,spr_i
.ent:	subq.w	#4,spr_i
	bmi	.nb
	move.l	spr_blk,a0
	add.w	spr_i,a0
	move.b	(a0),d0			; byte 0
	bpl.s	.ent			; (bit 7: shown)
	moveq	#0,d6
	move.b	1(a0),d6		; the code
	btst	#4,2(a0)
	beq.s	.b0
	bset	#8,d6			; (the bank: code bit 8)
.b0:	move.l	spr_blk,d3		; ypos = the block's offset / 4 | the fine y
	sub.l	#SPR_RAM,d3
	lsr.w	#2,d3
	moveq	#$0F,d7
	and.b	d0,d7
	or.w	d7,d3
	moveq	#0,d7
	move.b	3(a0),d7		; x
	btst	#6,d0
	beq.s	.small
	lsr.w	#2,d6			; 16 x 16: the image code >> 2, picture X = ypos - 40, line GUARD + 232 - x
	sub.w	#40,d3
	move.w	#GUARD+232,d5
	bra.s	.both
.small:	add.w	#128,d6			; 8 x 8: the image 128 + code, X = ypos - 32, line GUARD + 240 - x
	sub.w	#32,d3
	move.w	#GUARD+240,d5
.both:	sub.w	d7,d5
	lsl.w	#6,d6			; the key: image << 6 | colour << 2 | flip x << 1 | flip y
	moveq	#$0F,d7
	and.b	2(a0),d7
	lsl.w	#2,d7
	or.w	d7,d6
	btst	#5,d0
	beq.s	.f1
	addq.w	#2,d6
.f1:	btst	#4,d0
	beq.s	.f2
	addq.w	#1,d6
.f2:	bsr	draw_one
	bra	.ent
.nb:	sub.l	#$40,spr_blk
	cmp.l	#SPR_RAM+$80,spr_blk
	bhs	.blk
	move.w	draw_idx,d0
	add.w	d0,d0
	lea	dmg_n,a0
	move.w	spr_n,(a0,d0.w)
	rts

; held_regs: the generated code's registers, kept from sprite to sprite (draw_one): a1 END1, a6 END3, a3 DYI,
; a5 Y count, a4 the destination's low word, a2 control, d1 = 4, d2 = $C0, d4 = 160
held_regs:
	lea	B_END1.w,a1
	lea	B_END3.w,a6
	lea	B_DYI.w,a3
	lea	B_YC.w,a5
	lea	B_DST+2.w,a4
	lea	B_CTRL.w,a2
	moveq	#4,d1
	moveq	#-$40,d2
	move.w	#LB,d4
	rts

; draw_one: d3 = picture X, d5 = buffer line, d6 = the key (image << 6 | colour << 2 | flip x << 1 | flip y).  The
; generated path (tools/assets.py sprite_programs) with the held registers; unprepared shapes and 64 KB crossings go to
; draw_cell (the row path).  d0 d3 d5-d7 a0 used.
draw_one:
	cmp.w	#-16,d3
	ble	.out
	cmp.w	#PICW,d3
	bge	.out
	move.w	d3,cell_x
	move.w	d5,cell_y
	move.w	d6,cell_key
	moveq	#0,d0
	move.w	d6,d0
	lsl.l	#2,d0
	lea	sc_index,a0
	move.l	(a0,d0.l),d7		; the slot (rec.l, src.l, n, rows, planes)
	beq	.slow
	move.l	d7,a0
	move.l	d7,cell_slot
	move.l	(a0),d6			; its shape's record (0: no generated code)
	if REN_GEN=0
	moveq	#0,d6
	endc
	beq	.slow
	add.w	#LEFT,d3		; screen x
	moveq	#15,d0
	and.w	d3,d0			; the shift (kept in d5's upper word)
	swap	d5
	move.w	d0,d5
	swap	d5
	tst.w	d0
	beq.s	.in
	cmp.w	#LEFT,d3		; across a side edge: the clipped variants (one word)
	blt.s	.cl
	cmp.w	#LEFT+PICW-16,d3
	blt.s	.in
	add.w	#32,d0			; (right: clip 2, the first word only)
	bra.s	.in
.cl:	add.w	#16,d0			; (left: clip 1, the second word only)
.in:	lsl.w	#2,d0			; (* 12)
	move.w	d0,a0
	add.w	d0,d0
	add.w	a0,d0
	add.l	d0,d6			; the variant: code, stream, damage offset, damage size
	lsr.w	#4,d3
	lsl.w	#3,d3			; the first word's byte in the line
	move.w	d5,d0
	add.w	d0,d0
	add.w	d0,d0
	lea	line_off,a0
	move.l	(a0,d0.w),d0
	add.w	d3,d0			; the offset in the buffer
	move.l	draw_base,d3
	add.l	d0,d3			; the destination
	cmp.w	#$FFFF-15*LB-16,d3	; (the code steps the low word: no 64 KB crossing)
	bhi	.slow
	move.l	d6,a0
	move.w	10(a0),d7		; the damage: words a line << 8 | lines (0: nothing drawn)
	beq	.out
	add.w	8(a0),d0		; (the drawn rows' first line, the drawn word)
	move.l	dmg_ptr,a0
	move.l	d0,(a0)+		; the offset, the words a line, the lines
	moveq	#0,d0
	move.b	d7,d0
	lsr.w	#8,d7
	move.w	d7,(a0)+
	move.w	d0,(a0)+
	move.l	a0,dmg_ptr
	addq.w	#1,spr_n
	move.l	d3,B_DST.w		; (the high word; the code writes the low word)
	move.l	cell_slot,a0
	move.l	4(a0),B_SRC.w		; (the slot's plane words)
	cmp.w	#16,last_mode
	beq.s	.set
	move.w	#16,last_mode
	clr.w	B_SXI.w			; (source X increment 0, Y increment 2: every pass type)
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
.set:	move.l	d6,a0			; the variant: its code, its stream
	move.l	(a0)+,-(sp)
	move.l	(a0),a0
	swap	d5
	move.w	d5,d7			; the skew: alone (d7), with NFSR (d5), with FXSR (d6)
	moveq	#NFSR,d5
	or.b	d7,d5
	moveq	#FXSR,d6
	or.b	d7,d6
	move.w	d3,d0			; (the destination's low word)
	rts				; (into the code; it returns to draw_one's caller)
.out:	rts
.slow:	movem.l	d1-d2/d4/a1-a6,-(sp)	; the row path (it lists its damage itself)
	move.w	cell_key,d2
	move.w	cell_x,d3
	move.w	cell_y,d4
	bsr	draw_cell
	movem.l	(sp)+,d1-d2/d4/a1-a6
	rts

; draw_cell: d2 = the key, d3 = picture X (-15 .. 191), d4 = buffer line.  Bakes it on a miss, clips it at the edges,
; draws it, lists its damage.
draw_cell:
	move.w	d2,cell_key
	move.w	d3,cell_x
	move.w	d4,cell_y
	bsr	sprite_baked		; a0 = the slot
	addq.l	#8,a0			; (its header: the shape record, the plane words' address)
	move.w	cell_x,d0
	add.w	#LEFT,d0		; screen x
	moveq	#15,d5
	and.w	d0,d5			; the shift
	and.w	#-16,d0			; the first word's x
	tst.w	d5
	bne.s	.sh
	moveq	#4,d6			; one word (inside: culled already otherwise)
	moveq	#4,d4			; (its words a line in the damage)
	bra.s	.mode
.sh:	moveq	#0,d6
	moveq	#8,d4
	cmp.w	#LEFT,d0
	bge.s	.l
	moveq	#8,d6			; the first word in the band: left clipped
	moveq	#4,d4
	add.w	#16,d0
	bra.s	.mode
.l:	cmp.w	#LEFT+PICW-16,d0
	blt.s	.mode
	moveq	#12,d6			; the second word in the band: right clipped
	moveq	#4,d4
.mode:	move.w	d6,cell_mode
	move.w	cell_y,d1		; the first drawn word's offset
	add.w	d1,d1
	add.w	d1,d1
	lea	line_off,a1
	move.l	(a1,d1.w),d1
	lsr.w	#1,d0
	add.w	d0,d1
	; the damage: the offset, the words a line
	addq.w	#1,spr_n
	move.l	dmg_ptr,a1
	move.l	d1,(a1)+
	move.w	d4,(a1)+
	move.w	#16,(a1)+
	move.l	a1,dmg_ptr
	move.l	draw_base,a1
	add.l	d1,a1
	move.w	(a0)+,d4		; the rows
	beq	.out
	move.w	d4,d1			; the plane words after the n rows (6 bytes each)
	add.w	d1,d1
	move.w	d1,d0
	add.w	d1,d1
	add.w	d0,d1
	subq.w	#1,d4
	lea	(a0,d1.w),a3
	move.l	a3,B_SRC.w
	lea	B_END1.w,a3
	lea	B_END3.w,a4
	lea	B_DST.w,a5
	lea	B_CTRL.w,a6
	moveq	#4,d3
	move.w	d5,d1
	moveq	#-$40,d6		; ($C0: start, HOG)
	moveq	#0,d7			; (the mask written last: none yet; a listed row's mask is never 0)
	move.w	cell_mode,d0
	cmp.w	last_mode,d0		; (the pass type's registers as the last sprite left them: only the skew)
	beq.s	.same
	move.w	d0,last_mode
	jmp	.modes(pc,d0.w)
.same:	jmp	.skews(pc,d0.w)
.skews:	bra.w	.k2
	bra.w	.k1
	bra.w	.kl
	bra.w	.kr
.k2:	or.b	#NFSR,d1
	move.b	d1,B_SKEW.w
	bra.w	.r2
.k1:	bra.w	.r1w
.kl:	or.b	#FXSR,d1
	move.b	d1,B_SKEW.w
	bra.w	.rl
.kr:	move.b	d1,B_SKEW.w
	bra.w	.rr
.modes:	bra.w	.m2
	bra.w	.m1
	bra.w	.ml
	bra.w	.mr
.out:	rts

	; a row: (row * 160).w, (mask << 16).l; lsr.l by the shift: the first word's end mask in the upper word, the
	; second's in the lower
	; two words: X count 2, NFSR, DXI 8, DYI -6
.m2:	move.w	#2,B_XC.w
	move.w	#2,B_SXI.w
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
	move.w	#-6,B_DYI.w
	or.b	#NFSR,d1
	move.b	d1,B_SKEW.w
.r2:	move.w	(a0)+,d0		; row * 160
	move.l	(a0)+,d1		; mask << 16
	cmp.l	d1,d7
	beq.s	.s2
	move.l	d1,d7
	lsr.l	d5,d1
	move.w	d1,(a4)
	swap	d1
	move.w	d1,(a3)
.s2:	lea	(a1,d0.w),a2
	move.l	a2,(a5)
	move.w	d3,6(a5)
	move.b	d6,(a6)
	dbf	d4,.r2
	rts
	; one word, no shift: X count 1, DYI 2
.m1:	move.w	#1,B_XC.w
	move.w	#2,B_SXI.w
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
	move.w	#2,B_DYI.w
	clr.b	B_SKEW.w
.r1w:	move.w	(a0)+,d0
	move.l	(a0)+,d1
	cmp.l	d1,d7
	beq.s	.s1
	move.l	d1,d7
	swap	d1
	move.w	d1,(a3)
.s1:	lea	(a1,d0.w),a2
	move.l	a2,(a5)
	move.w	d3,6(a5)
	move.b	d6,(a6)
	dbf	d4,.r1w
	rts
	; left clipped (the second word only): FXSR, source X increment 0, END1 = the mask's second word
.ml:	move.w	#1,B_XC.w
	clr.w	B_SXI.w
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
	move.w	#2,B_DYI.w
	or.b	#FXSR,d1
	move.b	d1,B_SKEW.w
.rl:	move.w	(a0)+,d0
	move.l	(a0)+,d1
	cmp.l	d1,d7
	beq.s	.sl
	move.l	d1,d7
	lsr.l	d5,d1
	move.w	d1,(a3)
.sl:	lea	(a1,d0.w),a2
	move.l	a2,(a5)
	move.w	d3,6(a5)
	move.b	d6,(a6)
	dbf	d4,.rl
	rts
	; right clipped (the first word only): END1 = the mask's first word
.mr:	move.w	#1,B_XC.w
	move.w	#2,B_SXI.w
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
	move.w	#2,B_DYI.w
	move.b	d1,B_SKEW.w
.rr:	move.w	(a0)+,d0
	move.l	(a0)+,d1
	cmp.l	d1,d7
	beq.s	.sr
	move.l	d1,d7
	lsr.l	d5,d1
	swap	d1
	move.w	d1,(a3)
.sr:	lea	(a1,d0.w),a2
	move.l	a2,(a5)
	move.w	d3,6(a5)
	move.b	d6,(a6)
	dbf	d4,.rr
	rts

; sprite_baked: d2 = the key -> a0 = the slot (baked now on a miss).  Keeps d5-d7.
sprite_baked:
	lea	sc_index,a0
	moveq	#0,d0
	move.w	d2,d0
	lsl.l	#2,d0
	move.l	(a0,d0.l),d1
	beq.s	.bake
	move.l	d1,a0
	rts
.bake:	move.w	sc_used,d1
	cmp.w	#SC_SLOTS,d1
	blo.s	.room
	movem.l	d0/d2/d5-d7,-(sp)	; (full: all again from now on; what is drawn stays)
	bsr	cache_flush
	movem.l	(sp)+,d0/d2/d5-d7
	moveq	#0,d1
.room:	addq.w	#1,sc_used
	mulu	#SC_SIZE,d1
	lea	sc_data,a0
	add.l	d1,a0
	lea	sc_index,a1
	move.l	a0,(a1,d0.l)
	movem.l	d2-d7/a0-a6,-(sp)
	bsr	bake_sprite
	movem.l	(sp)+,d2-d7/a0-a6
	rts

; bake_sprite: d2 = the key (image << 6 | colour << 2 | flip x << 1 | flip y), a0 = the slot.
; n, (row * 160, mask) for the opaque rows in row order, then their 4 plane words.  lb_spr: per image the turned
; sprite's 16 rows of (pen bit 0, pen bit 1) words, then the same with each row's bits reversed; flip x reverses the
; image's rows (16, or the 8 of an 8 x 8 image), flip y takes the second copy.
bake_sprite:
	moveq	#0,d0
	move.w	d2,d0
	lsr.w	#6,d0			; the image
	moveq	#15,d1			; (flip x: row ^ 15, or ^ 7 for an 8 x 8 image)
	cmp.w	#128,d0
	blo.s	.big
	moveq	#7,d1
.big:	move.w	d1,bake_flip
	lsl.l	#7,d0			; 128 bytes an image
	lea	lb_spr,a1
	add.l	d0,a1
	btst	#0,d2
	beq.s	.nfy
	lea	64(a1),a1		; (flip y: the bit-reversed copy)
.nfy:	moveq	#4,d1
	moveq	#$3C,d0
	and.w	d2,d0			; the colour * 4
	lea	lb_spen,a2
	add.w	d0,a2			; its 4 pens' STE colours
	lea	bake_rows,a3		; 16 x (mask, 4 planes)
	moveq	#0,d7			; the row
.row:	move.w	d7,d0
	btst	#1,d2
	beq.s	.nfx
	move.w	bake_flip,d4
	eor.w	d4,d0			; (flip x: the rows from the last)
.nfx:	lsl.w	#2,d0
	move.w	(a1,d0.w),d3		; pen bit 0
	move.w	2(a1,d0.w),d4		; pen bit 1
	move.w	d3,d5			; masks of pens 1-3 (pen 0 transparent)
	not.w	d5
	and.w	d4,d5			; m2 = ~b0 b1
	move.w	d4,d6
	not.w	d6
	and.w	d3,d6			; m1 = b0 ~b1
	and.w	d4,d3			; m3 = b0 b1
	move.w	d5,d4
	or.w	d6,d4
	or.w	d3,d4			; the opaque mask
	move.w	d4,(a3)+
	moveq	#0,d0			; plane k = the masks of the pens whose colour has bit k
.pl:	moveq	#0,d4
	btst	d0,1(a2)
	beq.s	.p1
	or.w	d6,d4
.p1:	btst	d0,2(a2)
	beq.s	.p2
	or.w	d5,d4
.p2:	btst	d0,3(a2)
	beq.s	.p3
	or.w	d3,d4
.p3:	move.w	d4,(a3)+
	addq.w	#1,d0
	cmp.w	d1,d0
	bne.s	.pl
	addq.w	#1,d7
	cmp.w	#16,d7
	bne	.row
	; the slot: the shape's record (lb_shapes), the plane words' address, the opaque rows in lb_order's order
	; (grouped by mask: the generated code's order), their plane words
	moveq	#0,d0			; shape = image << 2 | flips
	move.w	d2,d0
	moveq	#3,d1
	and.w	d2,d1
	lsr.w	#6,d0
	lsl.w	#2,d0
	or.w	d1,d0
	move.l	d0,d1
	add.l	d1,d1
	add.l	d1,d1
	lea	lb_shapes,a4
	move.l	(a4,d1.l),(a0)+
	move.l	a0,a5			; (the plane words' address: below)
	addq.l	#4,a0
	lsl.l	#4,d0			; (lb_order: 16 bytes a shape)
	lea	lb_order,a4
	add.l	d0,a4
	moveq	#0,d0			; n
.cnt:	cmp.w	#16,d0
	beq.s	.cn
	tst.b	(a4,d0.w)
	bmi.s	.cn
	addq.w	#1,d0
	bra.s	.cnt
.cn:	move.w	d0,(a0)+
	move.w	d0,d1
	add.w	d0,d0
	add.w	d1,d0
	add.w	d0,d0			; (6 bytes a row)
	lea	(a0,d0.w),a2		; the plane words' place
	move.w	d1,d0
	lsl.w	#3,d0
	lea	(a2,d0.w),a6		; the aligned copy's place (after them)
	move.l	a6,(a5)
	subq.w	#1,d1
	bmi.s	.none
.ord:	moveq	#0,d0
	move.b	(a4)+,d0		; the row: (row * 160, mask << 16), its planes
	move.w	d0,d3
	mulu	#10,d3
	lea	bake_rows,a3
	add.w	d3,a3
	mulu	#LB,d0
	move.w	d0,(a0)+
	move.w	(a3),(a0)+
	clr.w	(a0)+
	move.l	2(a3),(a2)+
	move.l	6(a3),(a2)+
	move.w	(a3)+,d3		; the aligned copy (engine/sprite_programs.py align_of): shifted left by the row's
	moveq	#0,d5			; empty columns (0 in every plane there, so a long shift of two planes is exact)
.lz:	tst.w	d3
	bmi.s	.al
	add.w	d3,d3
	addq.w	#1,d5
	bra.s	.lz
.al:	move.l	(a3)+,d4
	move.l	(a3),d6
	lsl.l	d5,d4
	lsl.l	d5,d6
	move.l	d4,(a6)+
	move.l	d6,(a6)+
	dbf	d1,.ord
.none:	rts

	section data,data
	include	"lb_assets.s"
	even
lb_tiles:	incbin	"lb_tiles.bin"
lb_spr:		incbin	"lb_spr.bin"
lb_order:	incbin	"lb_order.bin"
lb_sstream:	incbin	"lb_sstream.bin"
	even

	section bss,bss
	even
buf_base:	ds.l	NBUF+1
draw_base:	ds.l	1
dmg_ptr:	ds.l	1
spr_blk:	ds.l	1
shown_pal:	ds.w	16
black_pal:	ds.w	16
shown_idx:	ds.w	1
prev_idx:	ds.w	1
draw_idx:	ds.w	1
pic_shown:	ds.w	1
spr_n:		ds.w	1
spr_i:		ds.w	1
cell_x:		ds.w	1
cell_y:		ds.w	1
cell_mode:	ds.w	1
cell_key:	ds.w	1
cell_slot:	ds.l	1
last_mode:	ds.w	1
sc_used:	ds.w	1
bake_flip:	ds.w	1
dmg_n:		ds.w	NBUF
dl_n:		ds.w	NBUF
frame_ready:	ds.b	1
tiles_full:	ds.b	1
	even
dmg_list:	ds.b	NBUF*DMG_MAX*8		; per buffer: (offset.l, words a line.w, lines.w) a sprite
line_off:	ds.l	BL			; the offset of buffer line L
cell_off:	ds.l	1024			; a screen cell's first byte in a buffer (-1: not shown)
sel_tab:	ds.l	8*4			; per colour the four pens' plane selections
conv_out:	ds.l	8
vcopy:		ds.b	2048			; the video RAM as last converted
dl_flag:	ds.b	NBUF*1024
dl_list:	ds.w	NBUF*1024
bake_rows:	ds.w	16*5
	even
sc_index:	ds.l	NKEYS			; per key: its slot (0: not baked)
sc_data:	ds.b	SC_SLOTS*SC_SIZE
	cnop	0,256
buffers:	ds.b	(NBUF+1)*BUFSZ
