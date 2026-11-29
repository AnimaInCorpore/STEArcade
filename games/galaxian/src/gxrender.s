; The Galaxian family's picture on the STE (included by galaxian.s, scramble.s and frogger.s; the reference is
; games/galaxian/tools/gxboard.py, the assets games/galaxian/tools/gxassets.py).  Sprites after Pooyan's renderer
; (games/pooyan/src/render.s).
;
; The game defines GX_OBJ / GX_VRAM (the object and video RAM's 68000 addresses), GX_FROG (1: Frogger's nibble-swapped
; scroll and sprite y), GX_STARS (0 none, 1 Galaxian's scrolling stars: gx_stars_on, gx_star_org), GX_BULLETS (1
; Galaxian's 4-pixel shells and missile, 2 Scramble's 2-pixel yellow shells), GX_SCRBG (1: the blue background's
; enable is the byte GX_BGEN, bit 0; Scramble's blinking stars, GX_STARS 2: gx_stars_on, gx_blink), isr_count, cell_list / cell_dirty / cell_ptr / tiles_all (gx_mark_*).
;
; The arcade's screen is turned as MAME's ROT90 turns it: the picture is 224 x 256, picture pixel (X, Y) the raw pixel
; (x = Y, y = 239 - X), centred in the 320-pixel screen: black side bands of 48 pixels (three 16-pixel groups: the
; picture's edges lie on group boundaries), borders open (engine/rt/borders.s, PIC_TOP 10, PIC_LINES 256).  Three
; display buffers of BL lines x 160 bytes (buffer line = PIC_TOP + Y, screen x = 48 + X; 18 guard lines below).
;
; Tiles: a raw tile column tx (its own colour and vertical scroll: object RAM 2 tx + 1, 2 tx) is the picture's band of
; lines 8 tx .. 8 tx + 7, scrolled sideways.  Each band has a strip: its 32 cells turned, 256 pixels and the same again
; (512: a window never wraps), 4 planes after each other (plane, line, 32 words: 2 KB), pen 0 in the band's background
; colour.  A changed cell (cell_list: the stores the program made, gx_mark_*) is baked on first use per (background,
; colour, code) into tile_bake and written into its strip (twice); a band whose colour or background changed is
; written whole.  The window of the picture's band starts at strip pixel (16 - scroll) & 255.  A buffer's band is
; composed from its strip (gx_comp: a HOG Blitter copy a plane, skewed, FXSR) when its strip or its scroll changed
; since the buffer last showed it; everything drawn over the tiles (the stars, sprites and bullets) is restored from
; the strips the same way (or, for a star, by setting its pixel back to the background), the guard lines below the
; picture filled black.
;
; Stars (GX_STARS 1): the 17-bit generator's 256 stars (gx_stars.bin, the order of their steps): this frame's origin
; (gx_star_org) gives each its line and pixel; one is drawn where (y ^ (x >> 3)) & 1 and the pixel is background
; (index 0: behind any tile pixel, the black ones being GX_OBLACK), listed for the restore.
;
; Sprites: the 8 entries ($40 + 4 n: y, code / flip x / flip y, colour, x), 7 first (0 on top), are the 16 x 16 picture
; square at X = 224 - y', Y = x' (y' = (240 - (y - (n < 3))) & 255, x' = (x + 1) & 255; MAME's sprites_draw).  Baked on
; first use per (code, colour, flips) into a slot of the sprite cache (Pooyan's: its opaque rows in the order of
; gx_order, then their plane words, then the same aligned for the generated code: engine/sprite_programs.py, the
; coverage's shapes).  Others, 64 KB crossings and sprites the line buffer clips at the top (Y < 17: the first 17 of
; the arcade's 256 pixels) take the row path.  Clipped at the picture's group-aligned side edges (AGENTS.md: the inner
; word only; wholly outside: culled); the bottom: whole into the guard lines.
;
; Bullets: on each line the last of the shells (entries 0-2 matching y - 1, 3-6 matching y) and the missile (7), drawn
; over everything with the CPU (pixels of a column).

	ifnd REN_GEN
REN_GEN = 1				; 1: the generated shape code (gxassets.py); 0: every sprite on the row path (to measure)
	endc
	ifnd GX_STARS
GX_STARS = 0
	endc
	ifnd GX_SCRBG
GX_SCRBG = 0
	endc
BL = 284				; buffer lines: PIC_TOP above the picture, its 256, 18 guard lines
LB = 160
BUFSZ = BL*LB
NBUF = 3
PIC0 = PIC_TOP*LB			; the picture's line 0 in a buffer
LEFT = 48				; the picture's left edge (screen x)
STRIP = 2048				; a band's strip: 4 planes x 8 lines x 64 bytes
SC_SLOTS = 512				; sprite cache slots
SC_SIZE = 8+2+16*6+16*8+16*8		; the shape record, the aligned plane words' address, n, (row * 160, mask << 16) a row, the 4 plane words a row (the row path), the same aligned (the generated code)
RECT_MAX = 24				; damage rectangles a buffer (8 sprites, 8 bullets)
STAR_MAX = 256				; star pixels a buffer
TILE_KEYS = 4096			; (background << 3 | colour) << 8 | code
STAR_PERIOD = 131071
SPR_TOP = 17				; the line buffer hides the sprites' first 17 pixels (picture lines 0-16)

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

	section text,code

; PIXPUT colour, or-mask, and-mask, address: a pixel's plane word set (the colour's bit 0, consumed) or cleared, the
; address stepped to the next plane
PIXPUT	macro
	lsr.b	#1,\1
	bcc.s	.c\@
	or.w	\2,(\4)+
	bra.s	.d\@
.c\@:	and.w	\3,(\4)+
.d\@:
	endm
; PIXOR colour, mask, address: a background pixel's plane word set where the colour has the bit (consumed)
PIXOR	macro
	lsr.b	#1,\1
	bcc.s	.c\@
	or.w	\2,(\3)
.c\@:	addq.l	#2,\3
	endm

; ======================================================================================================================
; init_render: the buffers black, the caches empty, the palettes, the line offsets
; ======================================================================================================================
init_render:
	lea	buffers,a0
	move.l	#NBUF*BUFSZ/16-1,d0
.clr:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.clr
	lea	buffers,a0
	lea	buf_base,a1
	moveq	#NBUF-1,d0
.bb:	move.l	a0,(a1)+
	add.l	#BUFSZ,a0
	dbf	d0,.bb
	clr.w	shown_idx
	move.w	#-1,prev_idx
	clr.b	frame_ready
	st	tiles_full
	move.l	#cell_list,cell_ptr
	bsr	cache_flush
	lea	tile_ok,a0		; (no tile baked)
	move.w	#TILE_KEYS/4-1,d0
.tk:	clr.l	(a0)+
	dbf	d0,.tk
	lea	band_key,a0		; (every band's colour unknown: written whole)
	moveq	#31,d0
.bk:	st	(a0)+
	dbf	d0,.bk
	lea	buf_bver,a0		; (no buffer shows a band)
	move.w	#NBUF*32-1,d0
.bv:	move.w	#-1,(a0)+
	dbf	d0,.bv
	lea	gx_pal,a0		; the palettes: the picture's, black around it
	lea	shown_pal,a1
	lea	black_pal,a2
	moveq	#15,d0
.pal:	move.w	(a0)+,(a1)+
	clr.w	(a2)+
	dbf	d0,.pal
	lea	line_off,a0		; picture line Y's offset
	move.l	#PIC0,d0
	move.w	#256+18-1,d1
.lo:	move.l	d0,(a0)+
	add.l	#LB,d0
	dbf	d1,.lo
	lea	st_col,a0		; raw line y = 16 + i: screen x = 48 + 239 - y
	moveq	#0,d1
.sc:	move.w	#LEFT+223,d0
	sub.w	d1,d0
	move.w	d0,d2
	lsr.w	#4,d2
	lsl.w	#3,d2
	move.w	d2,(a0)+
	not.w	d0
	and.w	#15,d0
	moveq	#0,d2
	bset	d0,d2
	move.w	d2,(a0)+
	addq.w	#1,d1
	cmp.w	#224,d1
	bne.s	.sc
	sf	gx_star_bg
	; the video base: buffer 0
	move.l	buf_base,d0
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	rts

cache_flush:
	lea	sc_index,a0
	move.w	#4096/4-1,d0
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
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	addq.w	#1,pic_shown
.out:	movem.l	(sp)+,d0-d1/a0
	rts

; ======================================================================================================================
; render_frame: the strips brought up to date, then a free buffer brought to the arcade frame's picture and published
; ======================================================================================================================
render_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	gx_tiles
	bsr	gx_scrolls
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
	bsr	gx_redo_bands
	bsr	gx_restore
	bsr	gx_compose
	if GX_STARS
	bsr	gx_draw_stars
	endc
	bsr	draw_sprites
	bsr	gx_draw_bullets
	move.w	draw_idx,d0
	add.w	d0,d0
	lea	rect_n,a0
	move.w	rect_cnt,(a0,d0.w)
	move.w	draw_idx,d0
	addq.b	#1,d0
	move.b	d0,frame_ready
	addq.w	#1,pic_count
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ----------------------------------------------------------------------------------------------------------------------
; gx_tiles: the bands' keys (background, colour) from the object RAM; a band whose key changed is written whole, else
; the listed cells whose code changed (the first time, and after a block copy into the video RAM: every band)
; ----------------------------------------------------------------------------------------------------------------------
gx_tiles:
	lea	GX_OBJ+1,a0
	lea	band_key,a1
	lea	band_whole,a2
	lea	gx_colmap,a3
	moveq	#0,d7
.b:	moveq	#7,d0
	and.b	(a0),d0
	move.b	(a3,d0.w),d0		; the PROM colour
	if GX_FROG
	cmp.w	#16,d7			; (Frogger: the river's blue left of raw x 128, bands 0-15)
	bhs.s	.k
	or.b	#8,d0
	endc
	if GX_SCRBG
	btst	#0,GX_BGEN		; (Scramble: the blue background when enabled)
	beq.s	.k
	or.b	#8,d0
	endc
.k:	cmp.b	(a1,d7.w),d0
	beq.s	.same
	move.b	d0,(a1,d7.w)
	st	(a2,d7.w)
.same:	addq.l	#2,a0
	addq.w	#1,d7
	cmp.w	#32,d7
	bne.s	.b
	tst.b	tiles_full
	bne.s	.all
	tst.b	tiles_all
	beq.s	.list
.all:	sf	tiles_full
	sf	tiles_all
	lea	band_whole,a2
	moveq	#31,d0
.aw:	st	(a2)+
	dbf	d0,.aw
	lea	cell_dirty,a0		; (the list emptied)
	move.w	#1024/4-1,d0
.cd:	clr.l	(a0)+
	dbf	d0,.cd
	move.l	#cell_list,cell_ptr
	bra.s	.whole
.list:	move.l	cell_ptr,a4
	lea	cell_list,a3
	cmp.l	a3,a4
	beq.s	.whole
	move.l	a3,cell_ptr
.cell:	move.w	(a3)+,d7		; a written cell: its band written whole, or its code changed?
	lea	cell_dirty,a2
	clr.b	(a2,d7.w)
	moveq	#31,d0
	and.w	d7,d0
	lea	band_whole,a2
	tst.b	(a2,d0.w)
	bne.s	.next
	lea	GX_VRAM,a5
	move.b	(a5,d7.w),d0
	lea	tile_copy,a6
	cmp.b	(a6,d7.w),d0
	beq.s	.next
	move.b	d0,(a6,d7.w)
	movem.l	a3-a4,-(sp)
	bsr	gx_cell
	movem.l	(sp)+,a3-a4
.next:	cmp.l	a4,a3
	blo.s	.cell
.whole:	lea	band_whole,a2		; the bands written whole
	moveq	#0,d6
.wb:	tst.b	(a2,d6.w)
	beq.s	.wn
	clr.b	(a2,d6.w)
	move.w	d6,d7			; cell = ty * 32 + band
.wc:	lea	GX_VRAM,a5
	move.b	(a5,d7.w),d0
	lea	tile_copy,a6
	move.b	d0,(a6,d7.w)
	movem.l	d6/a2,-(sp)
	bsr	gx_cell
	movem.l	(sp)+,d6/a2
	add.w	#32,d7
	cmp.w	#1024,d7
	blo.s	.wc
.wn:	addq.w	#1,d6
	cmp.w	#32,d6
	bne.s	.wb
	rts

; gx_cell: d7.w = the cell (ty * 32 + band), d0.b = its code.  Its image (baked on first use) written into the band's
; strip (twice), the band's version counted.  Keeps d7.
gx_cell:
	moveq	#31,d1
	and.w	d7,d1			; the band
	move.w	d7,d2
	lsr.w	#5,d2			; ty
	moveq	#0,d3			; the key: band key << 8 | code
	lea	band_key,a0
	move.b	(a0,d1.w),d3
	lsl.w	#8,d3
	move.b	d0,d3
	lea	tile_ok,a0
	tst.b	(a0,d3.w)
	bne.s	.baked
	st	(a0,d3.w)
	bsr	bake_tile
.baked:	moveq	#0,d4
	move.w	d3,d4
	lsl.l	#5,d4
	lea	tile_bake,a0
	add.l	d4,a0
	moveq	#0,d4
	move.w	d1,d4
	lsl.l	#8,d4
	lsl.l	#3,d4
	lea	strips,a1
	add.l	d4,a1
	moveq	#31,d4
	sub.w	d2,d4
	add.w	d4,a1			; the cell's byte in the band's lines (raw row 8 ty + 7 is its first pixel)
	rept	8
	move.b	(a0)+,d4
	move.b	d4,REPTN*64(a1)
	move.b	d4,REPTN*64+32(a1)
	move.b	(a0)+,d4
	move.b	d4,512+REPTN*64(a1)
	move.b	d4,512+REPTN*64+32(a1)
	move.b	(a0)+,d4
	move.b	d4,1024+REPTN*64(a1)
	move.b	d4,1024+REPTN*64+32(a1)
	move.b	(a0)+,d4
	move.b	d4,1536+REPTN*64(a1)
	move.b	d4,1536+REPTN*64+32(a1)
	endr
	lea	band_ver,a0
	add.w	d1,d1
	addq.w	#1,(a0,d1.w)
	rts

; bake_tile: d3.w = the key.  tile_bake + key * 32: per row the 4 STE plane bytes (plane 0 first).  gx_tiles: per code
; the turned tile's 8 rows of 4 pen plane bytes; gx_tpen: colour * 4 + pen -> the STE index, $FF for pen 0 (the
; band's background: gx_bgidx).  Keeps d1-d3, d7.
bake_tile:
	movem.l	d1-d3/d7,-(sp)
	move.w	d3,d0
	lsr.w	#8,d0
	moveq	#7,d1
	and.w	d0,d1			; the colour
	lsr.w	#3,d0			; the background
	lea	gx_bgidx,a2
	move.b	(a2,d0.w),d2
	lea	gx_tpen,a2
	add.w	d1,d1
	add.w	d1,d1
	add.w	d1,a2
	lea	bake_pens,a3
	moveq	#3,d1
.pp:	move.b	(a2)+,d0
	cmp.b	#$FF,d0
	bne.s	.op
	move.b	d2,d0
.op:	move.b	d0,(a3)+
	dbf	d1,.pp
	moveq	#0,d0
	move.b	d3,d0
	lsl.w	#5,d0
	lea	gx_tileimg,a2
	add.w	d0,a2
	moveq	#0,d0
	move.w	d3,d0
	lsl.l	#5,d0
	lea	tile_bake,a4
	add.l	d0,a4
	lea	bake_pens,a3
	moveq	#7,d6
.row:	move.b	(a2)+,d1		; the pens' bit planes 0-1 (2-3 are 0)
	move.b	(a2)+,d2
	addq.l	#2,a2
	rept	8
	moveq	#0,d0
	add.b	d2,d2
	addx.b	d0,d0
	add.b	d1,d1
	addx.b	d0,d0
	move.b	(a3,d0.w),d0		; the pixel's STE index
	lsr.b	#1,d0
	addx.b	d3,d3
	lsr.b	#1,d0
	addx.b	d4,d4
	lsr.b	#1,d0
	addx.b	d5,d5
	lsr.b	#1,d0
	addx.b	d7,d7
	endr
	move.b	d3,(a4)+
	move.b	d4,(a4)+
	move.b	d5,(a4)+
	move.b	d7,(a4)+
	dbf	d6,.row
	movem.l	(sp)+,d1-d3/d7
	rts

; gx_scrolls: the bands' scroll bytes from the object RAM (Frogger: the nibbles swapped)
gx_scrolls:
	lea	GX_OBJ,a0
	lea	cur_scroll,a1
	moveq	#31,d0
.s:	move.b	(a0),d1
	if GX_FROG
	rol.b	#4,d1
	endc
	move.b	d1,(a1)+
	addq.l	#2,a0
	dbf	d0,.s
	rts

; gx_redo_bands: per band of the buffer being drawn, whether it is composed again (band_redo): its strip's version or
; its scroll differ from what the buffer shows; the buffer's record then updated
gx_redo_bands:
	move.w	draw_idx,d0
	move.w	d0,d1
	lsl.w	#6,d0
	lea	buf_bver,a0
	add.w	d0,a0			; its versions (32 words)
	lsl.w	#5,d1
	lea	buf_bscr,a1
	add.w	d1,a1			; its scrolls (32 bytes)
	lea	band_ver,a2
	lea	cur_scroll,a3
	lea	band_redo,a4
	moveq	#31,d0
.b:	sf	(a4)
	move.w	(a2)+,d1
	cmp.w	(a0),d1
	beq.s	.v
	move.w	d1,(a0)
	st	(a4)
.v:	move.b	(a3)+,d1
	cmp.b	(a1),d1
	beq.s	.n
	move.b	d1,(a1)
	st	(a4)
.n:	addq.l	#2,a0
	addq.l	#1,a1
	addq.l	#1,a4
	dbf	d0,.b
	rts

; ----------------------------------------------------------------------------------------------------------------------
; gx_comp: a piece of a band composed from its strip into the buffer being drawn (draw_base): d0.w = the band, d1.w =
; its first line (0-7), d2.w = the lines, d3.w = the first group of the picture (0-13), d4.w = the groups.  A HOG
; Blitter copy a plane (blit_go: pieces of at most ~256 bus cycles): source X increment 2, destination 8; the window
; starts at strip pixel P = (16 - scroll + 16 g) & 255; P % 16 = k > 0: FXSR, skew 16 - k.  Uses d0, d5-d7, a0-a1.
; ----------------------------------------------------------------------------------------------------------------------
gx_comp:
	lea	cur_scroll,a0
	moveq	#0,d5
	move.b	(a0,d0.w),d5
	move.w	d3,d6
	lsl.w	#4,d6
	add.w	#16,d6
	sub.w	d5,d6
	and.w	#255,d6			; P
	moveq	#15,d7
	and.w	d6,d7			; k
	lsr.w	#4,d6
	add.w	d6,d6			; the first source word's byte in the line
	moveq	#0,d5
	move.w	d0,d5
	lsl.l	#8,d5
	lsl.l	#3,d5
	lea	strips,a0
	add.l	d5,a0
	move.w	d1,d5
	lsl.w	#6,d5
	add.w	d5,d6
	add.w	d6,a0			; the source (plane 0)
	move.w	d0,d5
	lsl.w	#3,d5
	add.w	d1,d5
	add.w	d5,d5
	add.w	d5,d5
	lea	line_off,a1
	move.l	(a1,d5.w),d5
	add.l	draw_base,d5
	moveq	#3,d6
	add.w	d3,d6
	lsl.w	#3,d6
	ext.l	d6
	add.l	d6,d5
	move.l	d5,a1			; the destination (plane 0)
	move.w	#2,B_SXI.w
	move.w	#8,B_DXI.w
	moveq	#-1,d5
	move.w	d5,B_END1.w
	move.w	d5,B_END2.w
	move.w	d5,B_END3.w
	move.w	#$0203,B_HOP.w
	move.w	d4,B_XC.w
	move.w	d4,d5
	subq.w	#1,d5
	lsl.w	#3,d5
	move.w	#LB,d6
	sub.w	d5,d6
	move.w	d6,B_DYI.w		; 160 - 8 (n - 1)
	move.w	d4,d5
	add.w	d5,d5
	moveq	#64,d6
	sub.w	d5,d6			; 64 - 2 n (FXSR: n + 1 reads a line)
	tst.w	d7
	bne.s	.sk
	addq.w	#2,d6			; 64 - 2 (n - 1)
	clr.b	B_SKEW.w
	bra.s	.go
.sk:	moveq	#16,d5
	sub.w	d7,d5
	or.b	#FXSR,d5
	move.b	d5,B_SKEW.w
.go:	move.w	d6,B_SYI.w
	moveq	#8,d5			; the lines a start: at most ~64 bus accesses (~256 cycles: 2 n + 1 a line)
	cmp.w	#2,d4
	bls.s	.l8
	moveq	#2,d5
.l8:	moveq	#3,d7
.pl:	move.l	a0,B_SRC.w
	move.l	a1,B_DST.w
	move.w	d2,d6
.pc:	move.w	d5,d0
	cmp.w	d6,d0
	bls.s	.pd
	move.w	d6,d0
.pd:	move.w	d0,B_YC.w
	move.b	#$C0,B_CTRL.w		; (HOG; the addresses run on)
	sub.w	d0,d6
	bne.s	.pc
	lea	512(a0),a0
	addq.l	#2,a1
	dbf	d7,.pl
	rts

; gx_compose: the bands to compose again, whole
gx_compose:
	lea	band_redo,a2
	moveq	#0,d0
.b:	tst.b	(a2,d0.w)
	beq.s	.n
	movem.l	d0/a2,-(sp)
	moveq	#0,d1
	moveq	#8,d2
	moveq	#0,d3
	moveq	#14,d4
	bsr	gx_comp
	movem.l	(sp)+,d0/a2
.n:	addq.w	#1,d0
	cmp.w	#32,d0
	bne.s	.b
	rts

; ----------------------------------------------------------------------------------------------------------------------
; gx_restore: the buffer's last stars set back to the background, its last rectangles (sprites, bullets) composed
; again from the strips (in bands not composed whole anyway), the guard lines below the picture filled black
; ----------------------------------------------------------------------------------------------------------------------
gx_restore:
	move.w	draw_idx,d0
	add.w	d0,d0
	lea	star_n,a0
	move.w	(a0,d0.w),d7
	clr.w	(a0,d0.w)
	lsr.w	#1,d0
	mulu	#STAR_MAX*6,d0
	lea	star_list,a0
	add.l	d0,a0
	subq.w	#1,d7
	bmi.s	.rects
	move.b	gx_star_bg,d2		; (the background's index: where a band is composed again, harmless)
	bne.s	.sb
.st:	move.l	(a0)+,a2		; the word of plane 0
	move.w	(a0)+,d1		; the pixel's mask
	not.w	d1
	and.w	d1,(a2)+
	and.w	d1,(a2)+
	and.w	d1,(a2)+
	and.w	d1,(a2)
	dbf	d7,.st
	bra.s	.rects
.sb:	move.l	(a0)+,a2
	move.w	(a0)+,d1
	move.w	d1,d3
	not.w	d3
	move.b	d2,d4
	PIXPUT	d4,d1,d3,a2
	PIXPUT	d4,d1,d3,a2
	PIXPUT	d4,d1,d3,a2
	PIXPUT	d4,d1,d3,a2
	dbf	d7,.sb
.rects:	move.w	draw_idx,d0
	add.w	d0,d0
	lea	rect_n,a0
	move.w	(a0,d0.w),d7
	clr.w	(a0,d0.w)
	lsr.w	#1,d0
	mulu	#RECT_MAX*8,d0
	lea	rect_list,a5
	add.l	d0,a5
	subq.w	#1,d7
	bmi	.out
.r:	move.w	(a5)+,d5		; the first line Y
	move.w	(a5)+,d6		; the lines
	move.w	(a5)+,d3		; the first group
	move.w	(a5)+,d4		; the groups
	add.w	d5,d6			; (the end)
.piece:	cmp.w	#256,d5
	bhs.s	.guard
	move.w	d5,d0
	lsr.w	#3,d0			; the band
	moveq	#7,d1
	and.w	d5,d1			; its line
	moveq	#8,d2
	sub.w	d1,d2
	move.w	d6,a6
	sub.w	d5,a6
	cmp.w	a6,d2
	bls.s	.p1
	move.w	a6,d2			; the lines in this band
.p1:	add.w	d2,d5
	lea	band_redo,a1
	tst.b	(a1,d0.w)
	bne.s	.p2
	movem.l	d3-d7,-(sp)
	bsr	gx_comp
	movem.l	(sp)+,d3-d7
.p2:	cmp.w	d6,d5
	blo.s	.piece
	bra.s	.rn
.guard:	sub.w	d5,d6			; the guard lines: black
	move.w	d5,d0
	add.w	d0,d0
	add.w	d0,d0
	lea	line_off,a1
	move.l	(a1,d0.w),d0
	add.l	draw_base,d0
	moveq	#3,d1
	add.w	d3,d1
	lsl.w	#3,d1
	ext.l	d1
	add.l	d1,d0
	move.l	d0,B_DST.w
	move.w	d4,d0
	lsl.w	#2,d0			; the words a line
	move.w	d0,B_XC.w
	move.w	#2,B_DXI.w
	move.w	#LB+2,d1
	sub.w	d0,d1
	sub.w	d0,d1
	move.w	d1,B_DYI.w
	moveq	#-1,d0
	move.w	d0,B_END1.w
	move.w	d0,B_END2.w
	move.w	d0,B_END3.w
	move.w	#$0000,B_HOP.w		; (HOP 0, OP 0: black)
	clr.b	B_SKEW.w
	move.w	d6,B_YC.w
	bsr	blit_go_fill
.rn:	dbf	d7,.r
.out:	rts

	if GX_STARS=1
; ----------------------------------------------------------------------------------------------------------------------
; gx_draw_stars (Galaxian): the 256 stars of the generator's period (gx_stars: step.l, STE index * 4) at this frame's
; origin gx_star_org: step k is at r = (k - origin) mod the period, raw line r >> 9, pixel (r & 511) >> 1, shown on
; lines 16-239 where (y ^ (x >> 3)) & 1 (the period has no two stars on consecutive steps: gxassets.py) and the pixel
; is background (index 0).  Picture X = 239 - y (st_col: its group and mask), Y = x (line_off).  Listed (the word, the
; mask) for the restore.
; ----------------------------------------------------------------------------------------------------------------------
gx_draw_stars:
	tst.b	gx_stars_on
	beq	.out
	move.w	draw_idx,d0
	mulu	#STAR_MAX*6,d0
	lea	star_list,a2
	add.l	d0,a2
	move.l	a2,-(sp)		; (the list's start: the count at the end)
	move.l	draw_base,a3
	lea	st_col,a4
	lea	line_off,a5
	move.l	#STAR_PERIOD,a6
	move.l	gx_star_org,d6
	move.w	#$1FE,d5
	lea	gx_stars,a0
	move.w	#255,d7
.st:	move.l	(a0)+,d0		; k
	sub.l	d6,d0			; r = k - origin
	bpl.s	.p
	add.l	a6,d0
.p:	move.w	d0,d2
	and.w	d5,d2			; 2 x
	lsl.l	#7,d0
	swap	d0			; y (r >> 9)
	sub.w	#16,d0
	cmp.w	#224,d0
	bhs.s	.no			; (lines 16-239)
	move.w	d2,d1
	lsr.w	#4,d1			; x >> 3
	eor.w	d0,d1			; (y - 16: y's parity)
	lsr.w	#1,d1
	bcc.s	.no			; (y ^ (x >> 3)) & 1
	add.w	d2,d2
	move.l	(a5,d2.w),a1		; picture line Y = x: its offset
	add.w	d0,d0
	add.w	d0,d0
	move.l	(a4,d0.w),d3		; X = 239 - y: its group's byte << 16 | its mask
	move.w	d3,d4
	swap	d3
	add.w	d3,a1
	add.l	a3,a1			; the group's plane 0
	move.l	(a1),d1
	or.l	4(a1),d1
	move.w	d1,d3
	swap	d1
	or.w	d3,d1
	and.w	d4,d1
	bne.s	.no			; (not background)
	move.w	(a0),d1			; the STE index * 4: its plane bits set
	jmp	.col(pc,d1.w)
.no:	addq.l	#2,a0
	dbf	d7,.st
	bra	.end
.col:	bra.w	.c0
	bra.w	.c1
	bra.w	.c2
	bra.w	.c3
	bra.w	.c4
	bra.w	.c5
	bra.w	.c6
	bra.w	.c7
	bra.w	.c8
	bra.w	.c9
	bra.w	.c10
	bra.w	.c11
	bra.w	.c12
	bra.w	.c13
	bra.w	.c14
	bra.w	.c15
.c15:	or.w	d4,6(a1)
.c7:	or.w	d4,4(a1)
.c3:	or.w	d4,2(a1)
.c1:	or.w	d4,(a1)
.c0:	bra.s	.lst
.c14:	or.w	d4,6(a1)
.c6:	or.w	d4,4(a1)
.c2:	or.w	d4,2(a1)
	bra.s	.lst
.c13:	or.w	d4,6(a1)
.c5:	or.w	d4,4(a1)
	or.w	d4,(a1)
	bra.s	.lst
.c12:	or.w	d4,6(a1)
.c4:	or.w	d4,4(a1)
	bra.s	.lst
.c11:	or.w	d4,6(a1)
	or.w	d4,2(a1)
	or.w	d4,(a1)
	bra.s	.lst
.c10:	or.w	d4,6(a1)
	or.w	d4,2(a1)
	bra.s	.lst
.c9:	or.w	d4,6(a1)
	or.w	d4,(a1)
	bra.s	.lst
.c8:	or.w	d4,6(a1)
.lst:	move.l	a1,(a2)+		; listed: the word, the mask
	move.w	d4,(a2)+
	addq.l	#2,a0
	dbf	d7,.st
.end:	move.l	a2,d0
	sub.l	(sp)+,d0
	divu	#6,d0
	move.w	draw_idx,d1
	add.w	d1,d1
	lea	star_n,a0
	move.w	d0,(a0,d1.w)
.out:	rts
	endc

	if GX_STARS=2
; ----------------------------------------------------------------------------------------------------------------------
; gx_draw_stars (Scramble): the stars do not move; per blink state (gx_blink & 3) their pixels are listed
; (gxassets.py: gx_stars2, gx_s2_offs: 4 x the picture line, 4 x the raw line - 16 for st_col, 4 x the STE index).
; One is drawn where the pixel is background (index 0, or the blue's when GX_BGEN bit 0 is set), listed for the
; restore (gx_star_bg: the background's index).
; ----------------------------------------------------------------------------------------------------------------------
gx_draw_stars:
	moveq	#0,d0
	btst	#0,GX_BGEN
	beq.s	.b0
	move.b	gx_bgidx+1,d0
.b0:	move.b	d0,gx_star_bg
	tst.b	gx_stars_on
	beq	.out
	moveq	#0,d5			; the background's plane fills: planes 0-1 in d5, 2-3 in d6
	moveq	#0,d6
	lsr.b	#1,d0
	bcc.s	.f0
	move.l	#$FFFF0000,d5
.f0:	lsr.b	#1,d0
	bcc.s	.f1
	move.w	#$FFFF,d5
.f1:	lsr.b	#1,d0
	bcc.s	.f2
	move.l	#$FFFF0000,d6
.f2:	lsr.b	#1,d0
	bcc.s	.f3
	move.w	#$FFFF,d6
.f3:	move.w	draw_idx,d0
	mulu	#STAR_MAX*6,d0
	lea	star_list,a2
	add.l	d0,a2
	move.l	a2,-(sp)
	move.l	draw_base,a3
	lea	st_col,a4
	lea	line_off,a5
	moveq	#3,d0
	and.b	gx_blink,d0
	add.w	d0,d0
	lea	gx_s2_offs,a0
	move.w	(a0,d0.w),d0
	lea	gx_stars2,a0
	add.w	d0,a0
	move.w	(a0)+,d7
	subq.w	#1,d7
	bmi.s	.end
.st:	move.w	(a0)+,d2
	move.l	(a5,d2.w),a1		; picture line Y = x
	move.w	(a0)+,d0
	move.l	(a4,d0.w),d3		; X = 239 - y: its group's byte << 16 | its mask
	move.w	d3,d4
	swap	d3
	add.w	d3,a1
	add.l	a3,a1
	move.l	(a1),d1			; background?
	eor.l	d5,d1
	move.l	4(a1),d0
	eor.l	d6,d0
	or.l	d0,d1
	move.w	d1,d0
	swap	d1
	or.w	d0,d1
	and.w	d4,d1
	bne.s	.no
	move.l	a1,(a2)+		; listed: the word, the mask
	move.w	d4,(a2)+
	move.w	(a0)+,d0
	lsr.w	#2,d0			; the STE index
	move.w	d4,d3
	not.w	d3
	PIXPUT	d0,d4,d3,a1
	PIXPUT	d0,d4,d3,a1
	PIXPUT	d0,d4,d3,a1
	PIXPUT	d0,d4,d3,a1
	dbf	d7,.st
	bra.s	.end
.no:	addq.l	#2,a0
	dbf	d7,.st
.end:	move.l	a2,d0
	sub.l	(sp)+,d0
	divu	#6,d0
	move.w	draw_idx,d1
	add.w	d1,d1
	lea	star_n,a0
	move.w	d0,(a0,d1.w)
.out:	rts
	endc

; ----------------------------------------------------------------------------------------------------------------------
; gx_draw_bullets: the shells (the last of entries 0-6 on a line: 0-2 match y - 1) and the missile (7), over everything
; ----------------------------------------------------------------------------------------------------------------------
gx_draw_bullets:
	clr.w	bl_n			; (the lines a shell took)
	lea	GX_OBJ+$60,a4
	moveq	#6,d7
.sh:	move.w	d7,d0
	lsl.w	#2,d0
	moveq	#-1,d1
	sub.b	1(a4,d0.w),d1		; 255 - byte 1
	cmp.w	#3,d7
	bhs.s	.s1
	addq.b	#1,d1			; (entries 0-2 match y - 1)
.s1:	and.w	#255,d1
	cmp.w	#16,d1
	blo.s	.sn
	cmp.w	#239,d1
	bhi.s	.sn
	lea	bl_y,a0			; a higher entry on this line already?
	move.w	bl_n,d2
	bra.s	.t2
.t1:	cmp.w	(a0)+,d1
	beq.s	.sn
.t2:	dbf	d2,.t1
	move.w	d1,(a0)
	addq.w	#1,bl_n
	moveq	#0,d2
	move.b	3(a4,d0.w),d2
	if GX_BULLETS=1
	moveq	#GX_WHITE,d3
	else
	moveq	#GX_YELLOW,d3
	endc
	bsr	gx_bullet
.sn:	dbf	d7,.sh
	moveq	#-1,d1			; the missile
	sub.b	7*4+1(a4),d1
	and.w	#255,d1
	cmp.w	#16,d1
	blo.s	.out
	cmp.w	#239,d1
	bhi.s	.out
	moveq	#0,d2
	move.b	7*4+3(a4),d2
	moveq	#GX_YELLOW,d3
	bsr	gx_bullet
.out:	rts

; gx_bullet: d1.w = the raw line y (16-239), d2.w = byte 3, d3 = the STE index.  Galaxian: raw pixels 251 - b .. 254 - b,
; Scramble: 249 - b, 250 - b (those in 0-255): picture X = 239 - y, Y = the pixel; listed as a rectangle.  Keeps d7,
; a4.
gx_bullet:
	if GX_BULLETS=1
	move.w	#251,d4
	sub.w	d2,d4			; the first pixel
	moveq	#4,d5			; the pixels
	else
	move.w	#249,d4
	sub.w	d2,d4
	moveq	#2,d5
	endc
	tst.w	d4
	bpl.s	.b1
	add.w	d4,d5			; (clipped at raw x 0)
	moveq	#0,d4
.b1:	move.w	d4,d0
	add.w	d5,d0
	sub.w	#256,d0
	ble.s	.b2
	sub.w	d0,d5			; (clipped at raw x 255)
.b2:	tst.w	d5
	ble	.out
	move.w	#LEFT+239,d6
	sub.w	d1,d6			; screen x
	move.w	d6,d0
	lsr.w	#4,d0
	move.w	rect_cnt,d1		; listed (Y, lines, group, 1)
	cmp.w	#RECT_MAX,d1
	bhs.s	.nl
	addq.w	#1,rect_cnt
	move.l	rect_ptr,a0
	move.w	d4,(a0)+
	move.w	d5,(a0)+
	move.w	d0,(a0)
	subq.w	#3,(a0)+
	move.w	#1,(a0)+
	move.l	a0,rect_ptr
.nl:	lsl.w	#3,d0
	ext.l	d0
	move.l	draw_base,a1
	add.l	d0,a1
	not.w	d6
	and.w	#15,d6
	moveq	#0,d0
	bset	d6,d0			; the mask
	move.w	d0,d6
	not.w	d6
	lea	line_off,a0
	add.w	d4,d4
	add.w	d4,d4
	add.w	d4,a0
	subq.w	#1,d5
.px:	move.l	(a0)+,d1
	lea	(a1,d1.l),a2
	move.b	d3,d1
	PIXPUT	d1,d0,d6,a2
	PIXPUT	d1,d0,d6,a2
	PIXPUT	d1,d0,d6,a2
	PIXPUT	d1,d0,d6,a2
	dbf	d5,.px
.out:	rts

; ======================================================================================================================
; draw_sprites: the 8 entries ($40 + 4 n), 7 first (0 on top)
; ======================================================================================================================
draw_sprites:
	move.w	draw_idx,d0
	mulu	#RECT_MAX*8,d0
	lea	rect_list,a0
	add.l	d0,a0
	move.l	a0,rect_ptr
	clr.w	rect_cnt
	move.w	#-1,last_mode
	move.w	#$0203,B_HOP.w
	bsr	held_regs
GXSLOT	macro				; \1 = the entry, \2 = 1 for the first three (they match y - 1)
	lea	GX_OBJ+$40+4*\1,a0
	moveq	#\2,d0
	moveq	#0,d3
	moveq	#0,d5
	moveq	#0,d6
	moveq	#0,d7
	move.b	(a0),d3			; y
	move.b	1(a0),d6		; code, flip x, flip y
	move.b	2(a0),d7		; colour
	move.b	3(a0),d5		; x
	bsr	draw_one
	endm
	GXSLOT	7,0
	GXSLOT	6,0
	GXSLOT	5,0
	GXSLOT	4,0
	GXSLOT	3,0
	GXSLOT	2,1
	GXSLOT	1,1
	GXSLOT	0,1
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

; draw_one: d0 = 1 for entries 0-2, d3 = the y byte, d5 = the x byte, d6 = code / flips, d7 = the colour byte
; (zero-extended).  Picture X = 224 - y', Y = x'.  The generated path (gxassets.py: engine/sprite_programs.py) with
; the held registers; unprepared shapes, 64 KB crossings and sprites under the line buffer's clip (Y < 17) go to
; draw_cell (the row path).  Lists its rectangle.  d0 d3 d5-d7 a0 used.
draw_one:
	if GX_FROG
	rol.b	#4,d3
	endc
	sub.w	d0,d3			; y - (n < 3)
	move.w	#240,d0
	sub.w	d3,d0
	and.w	#255,d0			; y'
	move.w	#224,d3
	sub.w	d0,d3			; picture X
	cmp.w	#-16,d3
	ble	.out
	cmp.w	#224,d3
	bge	.out
	addq.w	#1,d5
	and.w	#255,d5			; picture Y
	cmp.w	#SPR_TOP-16,d5
	ble	.out			; (wholly under the line buffer's clip)
	move.w	d3,cell_x
	move.w	d5,cell_y
	moveq	#0,d0			; the key: code << 6 | colour << 2 | flip x << 1 | flip y
	move.b	d6,d0
	and.w	#63,d0
	lsl.w	#6,d0
	and.w	#7,d7
	lea	gx_colmap,a0
	move.b	(a0,d7.w),d7
	lsl.w	#2,d7
	or.w	d7,d0
	btst	#6,d6
	beq.s	.k1
	addq.w	#2,d0
.k1:	btst	#7,d6
	beq.s	.k2
	addq.w	#1,d0
.k2:	move.w	d0,cell_key
	move.w	d0,d6
	bsr	list_rect
	cmp.w	#SPR_TOP,d5
	blt	.slow			; (clipped at the top: the row path)
	if REN_GEN=0
	bra	.slow
	endc
	moveq	#0,d0
	move.w	d6,d0
	lsl.w	#2,d0
	lea	sc_index,a0
	move.l	(a0,d0.w),d7		; the slot
	beq	.slow
	move.l	d7,a0
	move.l	d7,cell_slot
	move.l	(a0),d6			; its shape's record (0: no generated code)
	beq	.slow
	add.w	#LEFT,d3		; screen x
	moveq	#15,d0
	and.w	d3,d0			; the shift
	tst.w	d0
	beq.s	.in
	cmp.w	#LEFT,d3		; across a side edge: the clipped variants (one word)
	blt.s	.cl
	cmp.w	#LEFT+224-16,d3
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
	tst.w	10(a0)			; (0: nothing drawn)
	beq	.out
	move.l	d3,B_DST.w		; (the high word; the code writes the low word)
	move.l	cell_slot,a0
	move.l	4(a0),B_SRC.w		; (the slot's aligned plane words)
	cmp.w	#16,last_mode
	beq.s	.set
	move.w	#16,last_mode
	clr.w	B_SXI.w			; (source X increment 0, Y increment 2: every pass type)
	move.w	#2,B_SYI.w
	move.w	#8,B_DXI.w
.set:	move.l	d6,a0			; the variant: its code, its stream
	move.l	(a0)+,-(sp)
	move.l	(a0),a0
	move.w	d3,d0			; (the destination's low word)
	rts				; (into the code; it returns to draw_one's caller)
.out:	rts
.slow:	movem.l	d1-d2/d4/a1-a6,-(sp)	; the row path
	move.w	cell_key,d2
	move.w	cell_x,d3
	move.w	cell_y,d4
	bsr	draw_cell
	movem.l	(sp)+,d1-d2/d4/a1-a6
	rts

; list_rect: the sprite's rectangle (cell_x, cell_y; lines from the clip at the top, groups within the picture) for
; the restore.  Keeps everything but a0.
list_rect:
	movem.l	d0-d3,-(sp)
	cmp.w	#RECT_MAX,rect_cnt
	bhs.s	.out
	addq.w	#1,rect_cnt
	move.l	rect_ptr,a0
	move.w	cell_y,d0
	moveq	#16,d1
	cmp.w	#SPR_TOP,d0
	bge.s	.y
	add.w	d0,d1
	sub.w	#SPR_TOP,d1
	moveq	#SPR_TOP,d0
.y:	move.w	d0,(a0)+
	move.w	d1,(a0)+
	move.w	cell_x,d0
	add.w	#LEFT,d0
	moveq	#15,d2
	and.w	d0,d2			; the shift
	asr.w	#4,d0
	subq.w	#3,d0			; the first group
	moveq	#1,d1
	tst.w	d2
	beq.s	.g
	moveq	#2,d1
.g:	tst.w	d0
	bpl.s	.g1
	addq.w	#1,d0			; (left edge: the second group only)
	moveq	#1,d1
.g1:	move.w	d0,d3
	add.w	d1,d3
	cmp.w	#14,d3
	bls.s	.g2
	moveq	#1,d1			; (right edge: the first only)
.g2:	move.w	d0,(a0)+
	move.w	d1,(a0)+
	move.l	a0,rect_ptr
.out:	movem.l	(sp)+,d0-d3
	rts

; draw_cell: d2 = the key, d3 = picture X (-15 .. 223), d4 = picture Y.  Bakes it on a miss, clips it at the edges and
; at the top (rows on lines 0-16 left out), draws it a HOG pass a row.
draw_cell:
	move.w	d2,cell_key
	move.w	d3,cell_x
	move.w	d4,cell_y
	bsr	sprite_baked		; a0 = the slot
	addq.l	#8,a0			; (its header: the shape record, the aligned plane words' address)
	move.w	cell_x,d0
	add.w	#LEFT,d0		; screen x
	moveq	#15,d5
	and.w	d0,d5			; the shift
	and.w	#-16,d0			; the first word's x
	tst.w	d5
	bne.s	.sh
	moveq	#4,d6			; one word (inside: culled already otherwise)
	bra.s	.mode
.sh:	moveq	#0,d6
	cmp.w	#LEFT,d0
	bge.s	.l
	moveq	#8,d6			; the first word in the band: left clipped
	add.w	#16,d0
	bra.s	.mode
.l:	cmp.w	#LEFT+224-16,d0
	blt.s	.mode
	moveq	#12,d6			; the second word in the band: right clipped
.mode:	move.w	d6,cell_mode
	move.w	cell_y,d1		; the first drawn word's offset
	add.w	d1,d1
	add.w	d1,d1
	lea	line_off,a1
	move.l	(a1,d1.w),d1
	lsr.w	#1,d0
	add.w	d0,d1
	move.l	draw_base,a1
	add.l	d1,a1
	move.w	(a0)+,d4		; the rows
	beq	.out
	move.w	d4,d1			; the plane words after the n rows (6 bytes each)
	add.w	d1,d1
	move.w	d1,d0
	add.w	d1,d1
	add.w	d0,d1
	lea	(a0,d1.w),a3
	moveq	#SPR_TOP,d0		; clipped at the top: the rows from line 17 on copied (with their plane words)
	sub.w	cell_y,d0
	ble.s	.top
	mulu	#LB,d0			; (the first row offset kept)
	lea	clip_rows,a4
	lea	clip_planes,a5
	moveq	#0,d1
	subq.w	#1,d4
.cp:	cmp.w	(a0),d0
	bhi.s	.cs
	move.w	(a0),(a4)+
	move.l	2(a0),(a4)+
	move.l	(a3),(a5)+
	move.l	4(a3),(a5)+
	addq.w	#1,d1
.cs:	addq.l	#6,a0
	addq.l	#8,a3
	dbf	d4,.cp
	move.w	d1,d4
	beq	.out
	lea	clip_rows,a0
	lea	clip_planes,a3
.top:	subq.w	#1,d4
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
	lsl.w	#2,d0
	move.l	(a0,d0.w),d1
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
	move.l	a0,(a1,d0.w)
	movem.l	d2-d7/a0-a6,-(sp)
	bsr	bake_sprite
	movem.l	(sp)+,d2-d7/a0-a6
	rts

; bake_sprite: d2 = the key (code << 6 | colour << 2 | flip x << 1 | flip y), a0 = the slot.
; The shape's record, the aligned plane words' address, n, (row * 160, mask << 16) for the opaque rows in gx_order's
; order, then their 4 plane words, then the same aligned.  gx_spr: per code the turned sprite's 16 rows of 4 pen plane
; words, then the same with the bits reversed; MAME's flip x reverses the rows, flip y the bits (the second copy).
bake_sprite:
	move.w	d2,d0
	lsr.w	#6,d0			; the code
	lsl.w	#8,d0			; 256 bytes a code
	lea	gx_spr,a1
	add.w	d0,a1
	btst	#0,d2
	beq.s	.nfy
	lea	128(a1),a1		; (flip y: the bit-reversed copy)
.nfy:	move.w	d2,d0
	and.w	#$3C,d0			; colour * 4
	lsl.w	#2,d0			; colour * 16
	lea	gx_spen,a2
	add.w	d0,a2			; its 16 pens' STE colours ($FF: transparent)
	lea	bake_rows,a3		; 16 x (mask, 4 planes)
	sub.l	a5,a5			; the row
.row:	move.w	a5,d0
	btst	#1,d2
	beq.s	.nfx
	eor.w	#15,d0			; (flip x: the rows from the last)
.nfx:	lsl.w	#3,d0
	movem.w	(a1,d0.w),d3-d6		; the pens' bit planes 0-3
	lea	bake_pix,a4		; the 16 pixels' STE colours
	moveq	#15,d1
.px:	moveq	#0,d0
	add.w	d6,d6
	addx.w	d0,d0
	add.w	d5,d5
	addx.w	d0,d0
	add.w	d4,d4
	addx.w	d0,d0
	add.w	d3,d3
	addx.w	d0,d0
	move.b	(a2,d0.w),(a4)+
	dbf	d1,.px
	lea	bake_pix,a4		; packed: the opaque mask, the 4 planes
	moveq	#0,d0
	moveq	#0,d3
	moveq	#0,d4
	moveq	#0,d5
	moveq	#0,d6
	moveq	#15,d1
.pk:	add.w	d0,d0
	add.w	d3,d3
	add.w	d4,d4
	add.w	d5,d5
	add.w	d6,d6
	move.b	(a4)+,d7
	bmi.s	.tr
	addq.w	#1,d0
	lsr.b	#1,d7
	bcc.s	.b1
	addq.w	#1,d3
.b1:	lsr.b	#1,d7
	bcc.s	.b2
	addq.w	#1,d4
.b2:	lsr.b	#1,d7
	bcc.s	.b3
	addq.w	#1,d5
.b3:	lsr.b	#1,d7
	bcc.s	.tr
	addq.w	#1,d6
.tr:	dbf	d1,.pk
	move.w	d0,(a3)+
	move.w	d3,(a3)+
	move.w	d4,(a3)+
	move.w	d5,(a3)+
	move.w	d6,(a3)+
	addq.w	#1,a5
	cmp.w	#16,a5
	bne	.row
	; the slot: the shape's record (gx_shapes), the aligned plane words' address, the opaque rows in gx_order's order
	; (grouped by mask: the generated code's order), their plane words, the same aligned
	moveq	#0,d0			; shape = code << 2 | flips
	move.w	d2,d0
	lsr.w	#4,d0
	and.w	#$FC,d0			; code << 2
	moveq	#3,d1
	and.w	d2,d1
	or.w	d1,d0
	move.w	d0,d1
	add.w	d1,d1
	add.w	d1,d1
	lea	gx_shapes,a4
	move.l	(a4,d1.w),(a0)+
	move.l	a0,a5			; (the aligned plane words' address: below)
	addq.l	#4,a0
	lsl.w	#4,d0			; (gx_order: 16 bytes a shape)
	lea	gx_order,a4
	add.w	d0,a4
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
	include	"gx_assets.s"
gx_spr:		incbin	"gx_spr.bin"
gx_tileimg:	incbin	"gx_tiles.bin"
gx_order:	incbin	"gx_order.bin"
gx_sstream:	incbin	"gx_sstream.bin"
	if GX_STARS=1
gx_stars:	incbin	"gx_stars.bin"
	endc
	if GX_STARS=2
gx_stars2:	incbin	"gx_stars2.bin"
	endc
	even

	section bss,bss
	even
buf_base:	ds.l	NBUF
draw_base:	ds.l	1
rect_ptr:	ds.l	1
shown_pal:	ds.w	16
black_pal:	ds.w	16
shown_idx:	ds.w	1
prev_idx:	ds.w	1
draw_idx:	ds.w	1
pic_shown:	ds.w	1
rect_cnt:	ds.w	1
cell_x:		ds.w	1
cell_y:		ds.w	1
cell_mode:	ds.w	1
cell_key:	ds.w	1
cell_slot:	ds.l	1
last_mode:	ds.w	1
sc_used:	ds.w	1
bl_n:		ds.w	1
bl_y:		ds.w	8
rect_n:		ds.w	NBUF
star_n:		ds.w	NBUF
frame_ready:	ds.b	1
tiles_full:	ds.b	1
band_key:	ds.b	32			; per band: its background << 3 | its PROM colour
band_whole:	ds.b	32			; per band: written whole this picture
band_redo:	ds.b	32			; per band: composed whole into the buffer being drawn
cur_scroll:	ds.b	32
buf_bscr:	ds.b	NBUF*32			; per buffer and band: the scroll it shows
bake_pens:	ds.b	4
	even
band_ver:	ds.w	32			; per band: its strip's version
buf_bver:	ds.w	NBUF*32			; per buffer and band: the version it shows
rect_list:	ds.b	NBUF*RECT_MAX*8		; per buffer: (Y, lines, group, groups) a rectangle
star_list:	ds.b	NBUF*STAR_MAX*6		; per buffer: (word.l, mask.w) a star
st_col:		ds.l	224			; per raw line y - 16: picture X's group byte << 16 | its mask
gx_star_bg:	ds.b	1			; the stars' background index (Galaxian: 0)
	even
line_off:	ds.l	256+18			; the offset of picture line Y in a buffer
tile_copy:	ds.b	1024
bake_rows:	ds.w	16*5
bake_pix:	ds.b	16
clip_rows:	ds.b	16*6
clip_planes:	ds.b	16*8
sc_index:	ds.l	4096			; per key: its slot (0: not baked)
sc_data:	ds.b	SC_SLOTS*SC_SIZE
tile_ok:	ds.b	TILE_KEYS		; per tile key: baked
tile_bake:	ds.b	TILE_KEYS*32		; per tile key: 8 rows of 4 plane bytes
strips:		ds.b	32*STRIP
	cnop	0,256
buffers:	ds.b	NBUF*BUFSZ
	section text,code
