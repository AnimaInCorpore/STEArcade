; Bomb Jack's picture on the STE (included by bombjack.s), after Pooyan's renderer (games/pooyan/src/render.s).
;
; The arcade's screen is turned as MAME's ROT90 turns it (tools/assets.py): the picture is 224 x 256, picture pixel
; (X, Y) the raw pixel (x = Y, y = 239 - X), centred in the 320-pixel screen: black side bands of 48 pixels (three
; 16-pixel groups: the picture's edges lie on group boundaries), borders open (engine/rt/borders.s, PIC_TOP 10,
; PIC_LINES 256).
;
; Colours: one 16-colour STE palette per background latch value (tools/assets.py: bj_keymap -> a table, bj_pals, its
; 4096-byte RGB444 -> index map in bj_maps).  pen_idx holds each of the 128 pens' index (its current colour in the
; palette RAM through the map); a pen whose index changes bumps its colour's epoch (col_epoch): the characters and
; sprites of that colour baked earlier are baked again, the cells of that colour composed again, and the background
; drawn again when its picture uses the colour.  The palette shown goes with the picture (buf_pal, vbl_video).
;
; Buffers of BL lines x 160 bytes: buffer line = PIC_TOP + Y, screen x = 48 + X; the 32 lines below the picture are
; guard lines for whole sprites (none can start above it).  Three display buffers, the clean screen (background and
; characters) and the background alone (bg_img).  A changed cell (render_tiles: the cells the program listed) is
; composed into the clean screen from bg_img and its baked character (movep.l: the background where the character is
; transparent) and listed for each display buffer.  A buffer is brought to the new picture from the clean screen (its
; last sprites' rectangles: short HOG Blitter copies; its listed cells: movep.l), then the sprites are drawn and the
; buffer published.
;
; Background: picture (latch & 15) of the maps ROM when latch bit 4 is set, else pen 0 everywhere (MAME fills the
; bitmap with pen 0).  Raw tile (col c, row r) is the picture's 16 x 16 square at X = 224 - 16 r, Y = 16 c (rows 1-14
; shown): a group of four plane words, drawn when the latch or one of its pens' indices changes, by pixel pairs
; (bj_bgpairs) through bg_ptab (per colour and pair the two pixels' bits of each plane in its byte of a long).
; Characters: raw cell (tx, ty) is the picture's 8 x 8 cell at X = 232 - 8 ty, Y = 8 tx (ty 2-29 shown): a byte of each
; plane in its group.  Baked on first use per (code, colour) into chr_bake: per row the keep mask (the background's
; bits, in all four bytes) and the four plane bytes.
; Sprites: entries 31 down to 8 (the last drawn on top), each 4 bytes at $9800 (code, attributes, y, x); a 16 x 16 one is
; the picture square at X = y - 17, Y = x; the pairs between the two control latches are 32 x 32 (the even entry: code
; | $40 modulo 64, X = y - 17 too), drawn as two 16-pixel-wide halves of 32 rows.  Baked on first use per (shape,
; colour) into a slot of the sprite cache (pen 0 transparent), with the colour's epoch: its opaque rows in bj_order's
; order (grouped by mask), each with its row offset and mask, their four plane words, the same aligned for the
; generated code (engine/sprite_programs.py, the coverage's shapes; docs/sprite-preparation.md).  Others and 64 KB
; crossings take the row path (draw_cell: a HOG pass a row).  Clipped at the picture's group-aligned side edges
; (AGENTS.md: the inner word only; wholly outside: culled); top and bottom: whole into the guard lines.

	ifnd REN_GEN
REN_GEN = 1				; 1: the generated shape code (tools/assets.py); 0: every sprite on the row path (to measure)
	endc
BL = 300				; buffer lines: PIC_TOP above the picture, its 256, 34 guard lines
LB = 160
BUFSZ = BL*LB
NBUF = 3
PIC0 = PIC_TOP*LB			; the picture's line 0 in a buffer
LEFT = 48				; the picture's left edge (screen x)
SC_SLOTS = 800				; sprite cache slots
SC_ROWS = 32
SC_SIZE = 20+2+SC_ROWS*6+SC_ROWS*8+SC_ROWS*8	; the shape record, the aligned plane words' address, the colour's 8 pen indices it was baked with, the next variant, n, (row * 160, mask << 16) a row, the 4 plane words a row (the row path), the same aligned (the generated code)
SC_WAYS = 20				; the variants of a key (its colour's pen indices: a flashing colour's states; the title's colour 4 has 6, the lit bomb's colour 11 up to 18)
SC_KEYS = 16*2048			; colour << 11 | shape
DMG_MAX = 48
CHR_KEYS = 8192				; code << 4 | colour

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

; ======================================================================================================================
; init_render: the buffers black, the caches empty, the cells' offsets
; ======================================================================================================================
init_render:
	lea	buffers,a0
	move.l	#(NBUF+2)*BUFSZ/16-1,d0
.clr:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	subq.l	#1,d0
	bpl.s	.clr
	lea	buffers,a0
	lea	buf_base,a1
	moveq	#NBUF+1,d0		; (buffers 0-2, then the clean screen, then the background)
.bb:	move.l	a0,(a1)+
	add.l	#BUFSZ,a0
	dbf	d0,.bb
	clr.w	shown_idx
	move.w	#-1,prev_idx
	clr.b	frame_ready
	st	tiles_full
	move.w	#-1,cur_table
	move.w	#-1,cur_bg
	move.l	#cell_list,cell_ptr
	lea	tile_col,a0		; (no cell composed: no colour)
	move.w	#1024/4-1,d0
.tc:	move.l	#-1,(a0)+
	dbf	d0,.tc
	lea	col_cells,a0
	move.w	#16*128/4-1,d0
.cl:	clr.l	(a0)+
	dbf	d0,.cl
	lea	col_epoch,a0		; (epoch 1: chr_ok 0 is never baked)
	moveq	#15,d0
.ce:	move.b	#1,(a0)+
	dbf	d0,.ce
	bsr	cache_flush
	lea	chr_ok,a0
	move.w	#CHR_KEYS/4-1,d0
.tk:	clr.l	(a0)+
	dbf	d0,.tk
	lea	shown_pal,a1		; black until the first picture
	lea	black_pal,a2
	moveq	#15,d0
.pal:	clr.w	(a1)+
	clr.w	(a2)+
	dbf	d0,.pal
	; the cells' offsets in a buffer (raw cell ty * 32 + tx; -1: not shown)
	lea	cell_off,a0
	moveq	#0,d1			; ty
.ty:	moveq	#0,d2			; tx
.tx:	moveq	#-1,d0
	cmp.w	#2,d1
	blo.s	.st
	cmp.w	#29,d1
	bhi.s	.st
	move.w	#280,d3			; screen x = 48 + 232 - 8 ty
	move.w	d1,d4
	lsl.w	#3,d4
	sub.w	d4,d3
	move.w	d3,d4
	lsr.w	#4,d4
	lsl.w	#3,d4			; the group's byte
	btst	#3,d3
	beq.s	.hi
	addq.w	#1,d4			; (the right half: the odd byte)
.hi:	move.w	d2,d0
	mulu	#8*LB,d0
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
	lea	line_off,a0		; picture line Y's offset
	move.l	#PIC0,d0
	move.w	#256+32-1,d1
.lo:	move.l	d0,(a0)+
	add.l	#LB,d0
	dbf	d1,.lo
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
	move.w	#SC_KEYS/4-1,d0
.c:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	dbf	d0,.c
	clr.w	sc_used
	rts

; ======================================================================================================================
; vbl_video: the published buffer (and its palette) shown from the next frame on
; ======================================================================================================================
vbl_video:
	movem.l	d0-d1/a0-a1,-(sp)
	move.w	shown_idx,prev_idx
	moveq	#0,d1
	move.b	frame_ready,d1
	beq.s	.out
	clr.b	frame_ready
	subq.w	#1,d1
	move.w	d1,shown_idx
	move.w	d1,d0
	lsl.w	#5,d0
	lea	buf_pal,a0
	add.w	d0,a0
	lea	shown_pal,a1
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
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
.out:	movem.l	(sp)+,d0-d1/a0-a1
	rts

; ======================================================================================================================
; render_frame: the colours, the background, the characters into the clean screen, then a free buffer brought to the
; arcade frame's picture and published
; ======================================================================================================================
render_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	render_colours
	bsr	render_bg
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
	move.w	draw_idx,d0		; the picture's palette
	move.w	d0,d1
	lsl.w	#5,d1
	lea	buf_pal,a1
	add.w	d1,a1
	lea	cur_pal,a0
	moveq	#7,d1
.cp:	move.l	(a0)+,(a1)+
	dbf	d1,.cp
	addq.b	#1,d0
	move.b	d0,frame_ready
	addq.w	#1,pic_count
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ----------------------------------------------------------------------------------------------------------------------
; render_colours: the table of the background latch's value; the pens' indices when it or the palette RAM changed;
; the colours whose pens changed: their epoch bumped, their bit in col_dirty
; ----------------------------------------------------------------------------------------------------------------------
render_colours:
	clr.w	col_dirty
	clr.l	pen_dirty
	clr.l	pen_dirty+4
	clr.l	pen_dirty+8
	clr.l	pen_dirty+12
	moveq	#$1F,d0
	and.b	Z_RAM+$9E00,d0
	lea	bj_keymap,a0
	moveq	#0,d1
	move.b	(a0,d0.w),d1		; the table
	cmp.w	cur_table,d1
	beq.s	.same
	move.w	d1,cur_table
	move.w	d1,d0
	lsl.w	#5,d0
	lea	bj_pals,a0
	add.w	d0,a0
	lea	cur_pal,a1
	moveq	#7,d0
.pl:	move.l	(a0)+,(a1)+
	dbf	d0,.pl
	moveq	#12,d0
	lsl.l	d0,d1
	add.l	#bj_maps,d1
	move.l	d1,cur_map
	st	pal_dirty
	lea	pal_shadow,a0		; (every pen anew)
	moveq	#63,d0
.pf:	move.l	#-1,(a0)+
	dbf	d0,.pf
.same:	tst.b	pal_dirty
	beq	.rainbow
	sf	pal_dirty
	lea	Z_RAM+$9C00,a0		; (pairs: GGGGRRRR, ----BBBB)
	lea	pal_shadow,a3		; (the pairs the pens were mapped from)
	lea	pen_idx,a1
	move.l	cur_map,a2
	moveq	#0,d3			; the dirty colours
	moveq	#0,d4			; the pen
.pen:	move.w	(a0)+,d0
	cmp.w	(a3)+,d0
	beq.s	.pn
	move.w	d0,-2(a3)
	cmp.w	#113,d4			; (the rainbows: their slots; pen 120 is palette 15's pen 0)
	blo.s	.map
	moveq	#15,d0
	cmp.w	#120,d4
	bhi.s	.got
	beq.s	.map
	moveq	#14,d0
	bra.s	.got
.map:	move.w	-2(a3),d0
	moveq	#15,d1
	and.w	d0,d1			; B
	lsr.w	#8,d0			; GGGGRRRR
	moveq	#15,d2
	and.b	d0,d2			; R
	lsl.w	#8,d2
	or.w	d2,d1
	lsr.b	#4,d0			; G
	lsl.w	#4,d0
	or.w	d0,d1
	move.b	(a2,d1.w),d0
.got:	cmp.b	(a1),d0
	beq.s	.pn
	move.b	d0,(a1)
	move.w	d4,d0
	lsr.w	#3,d0
	bset	d0,d3
	lea	pen_dirty,a4		; (the pen: bit 7 - b of byte k, pen 8 k + b)
	move.w	d4,d0
	lsr.w	#3,d0
	moveq	#7,d1
	and.w	d4,d1
	eor.w	#7,d1
	bset	d1,(a4,d0.w)
.pn:	addq.l	#1,a1
	addq.w	#1,d4
	cmp.w	#128,d4
	blo	.pen
	move.w	d3,col_dirty
	beq.s	.rainbow
	lea	col_epoch,a0		; the dirty colours' bakes are old
	moveq	#15,d0
.ep:	btst	d0,d3
	beq.s	.en
	addq.b	#1,(a0,d0.w)
	bne.s	.en
	addq.b	#1,(a0,d0.w)		; (0: never baked)
.en:	dbf	d0,.ep
.rainbow:				; the rainbow slots: the colours of pens 116 and 124 (assets.py RAINBOW_REP)
	lea	Z_RAM+$9C00+2*116,a0
	bsr	ste_colour
	move.w	d0,cur_pal+2*14
	lea	Z_RAM+$9C00+2*124,a0
	bsr	ste_colour
	move.w	d0,cur_pal+2*15
	rts

; ste_colour: a0 = a palette RAM pair (GGGGRRRR, ----BBBB) -> d0.w its STE colour word (a gun's lowest bit as bit 3)
ste_colour:
	lea	ste_nib(pc),a1
	moveq	#15,d1
	and.b	(a0),d1			; R
	move.b	(a1,d1.w),d0
	lsl.w	#4,d0
	moveq	#0,d1
	move.b	(a0),d1
	lsr.b	#4,d1			; G
	or.b	(a1,d1.w),d0
	lsl.w	#4,d0
	moveq	#15,d1
	and.b	1(a0),d1		; B
	or.b	(a1,d1.w),d0
	rts
ste_nib:	dc.b	0,8,1,9,2,10,3,11,4,12,5,13,6,14,7,15

; ----------------------------------------------------------------------------------------------------------------------
; render_bg: bg_img drawn again when the latch changed or a pen its picture shows changed its index (bj_bgpens; pen 0
; with the background off); then every cell composed again.  Otherwise the cells of the dirty colours are composed
; again.
; ----------------------------------------------------------------------------------------------------------------------
render_bg:
	moveq	#$1F,d0
	and.b	Z_RAM+$9E00,d0
	cmp.w	cur_bg,d0
	bne.s	.draw
	move.w	col_dirty,d1
	beq	.out
	btst	#4,d0
	bne.s	.on
	btst	#7,pen_dirty		; (off: pen 0)
	bne.s	.draw
	bra.s	.cells
.on:	moveq	#15,d2
	and.w	d0,d2
	lsl.w	#4,d2
	lea	bj_bgpens,a0
	add.w	d2,a0
	lea	pen_dirty,a1
	moveq	#3,d2
.uses:	move.l	(a0)+,d3
	and.l	(a1)+,d3
	bne.s	.draw
	dbf	d2,.uses
.cells:
	; the cells of the dirty colours (col_cells: per colour a bit per composed cell, cell 8 k + b at bit b of byte k)
	moveq	#15,d6
.cc:	btst	d6,d1
	beq.s	.cn
	move.w	d6,d0
	lsl.w	#7,d0
	lea	col_cells,a2
	add.w	d0,a2
	moveq	#0,d5			; the byte
.cb:	move.b	(a2,d5.w),d4
	beq.s	.cz
	moveq	#7,d3
.bit:	btst	d3,d4
	beq.s	.b0
	move.w	d5,d7
	lsl.w	#3,d7
	add.w	d3,d7
	bsr	mark_cell
.b0:	dbf	d3,.bit
.cz:	addq.w	#1,d5
	cmp.w	#128,d5
	blo.s	.cb
.cn:	dbf	d6,.cc
.out:	rts
.draw:	moveq	#$1F,d0			; (the latch again)
	and.b	Z_RAM+$9E00,d0
	move.w	d0,cur_bg
	st	tiles_full		; (every cell composed again)
	move.l	buf_base+(NBUF+1)*4,a5	; bg_img
	btst	#4,d0
	bne.s	.pic
	moveq	#0,d1			; off: pen 0's index everywhere
	move.b	pen_idx,d1
	moveq	#0,d2
	moveq	#0,d3
	moveq	#0,d4
	moveq	#0,d5
	lsr.b	#1,d1
	subx.w	d2,d2
	lsr.b	#1,d1
	subx.w	d3,d3
	lsr.b	#1,d1
	subx.w	d4,d4
	lsr.b	#1,d1
	subx.w	d5,d5
	lea	PIC0+LEFT/2(a5),a0
	move.w	#256-1,d6
.fl:	moveq	#13,d7
.fw:	movem.w	d2-d5,(a0)
	addq.l	#8,a0
	dbf	d7,.fw
	lea	LB-14*8(a0),a0
	dbf	d6,.fl
	rts
.pic:	bsr	bg_tables
	moveq	#15,d0
	and.w	cur_bg,d0
	moveq	#9,d1
	lsl.w	d1,d0
	lea	bj_bgmap,a4
	add.w	d0,a4			; the picture's codes; the attributes $100 further
	moveq	#1,d7			; raw row r (1-14)
.row:	moveq	#0,d6			; raw column c
.col:	move.w	d7,d0
	lsl.w	#4,d0
	add.w	d6,d0			; the cell
	moveq	#0,d1
	move.b	(a4,d0.w),d1		; code
	add.w	#$100,d0
	move.b	(a4,d0.w),d2		; attributes
	btst	#7,d2
	beq.s	.nf
	add.w	#256,d1			; (flip y: the mirrored variant)
.nf:	lsl.l	#7,d1			; (128 bytes a variant)
	lea	bj_bgpairs,a1
	add.l	d1,a1			; 16 rows of 8 pixel pairs
	and.w	#15,d2
	lsl.w	#8,d2
	lea	bg_ptab,a2
	add.w	d2,a2			; the colour's 64 longs
	moveq	#17,d0			; the group: x = 48 + 224 - 16 r
	sub.w	d7,d0
	lsl.w	#3,d0
	move.w	d6,d1			; line Y = 16 c
	lsl.w	#4,d1
	mulu	#LB,d1
	add.w	d0,d1
	add.l	#PIC0,d1
	lea	(a5,d1.l),a0
	moveq	#0,d0			; (the pair offsets are bytes: d0's upper part stays 0)
	moveq	#15,d2
.r:	moveq	#0,d1			; the left 8 pixels: a byte of each plane, plane 0 in the high byte
	rept	4
	lsl.l	#2,d1
	move.b	(a1)+,d0
	or.l	(a2,d0.w),d1
	endr
	movep.l	d1,0(a0)
	moveq	#0,d1			; the right 8
	rept	4
	lsl.l	#2,d1
	move.b	(a1)+,d0
	or.l	(a2,d0.w),d1
	endr
	movep.l	d1,1(a0)
	lea	LB(a0),a0
	dbf	d2,.r
	addq.w	#1,d6
	cmp.w	#16,d6
	blo	.col
	addq.w	#1,d7
	cmp.w	#15,d7
	blo	.row
	rts

; bg_tables: bg_ptab, per colour c and pixel pair (left << 3 | right) a long: plane k's two bits (left, right) at bits
; 25 - 8 k and 24 - 8 k (plane 0 in the high byte), from the pens' indices
bg_tables:
	lea	bg_ptab,a0
	lea	pen_idx,a1
	moveq	#0,d7			; colour * 8
.c:	moveq	#0,d6			; left pen
.a:	moveq	#0,d5			; right pen
.b:	move.w	d7,d0
	add.w	d6,d0
	move.b	(a1,d0.w),d1		; the left pixel's index
	move.w	d7,d0
	add.w	d5,d0
	move.b	(a1,d0.w),d2		; the right pixel's index
	moveq	#0,d3
	moveq	#0,d4			; planes 0 .. 3 (shifted in from the low byte: plane 0 ends in the high byte)
.p:	lsl.l	#8,d3
	btst	d4,d1
	beq.s	.l0
	addq.b	#2,d3
.l0:	btst	d4,d2
	beq.s	.r0
	addq.b	#1,d3
.r0:	addq.w	#1,d4
	cmp.w	#4,d4
	blo.s	.p
	move.l	d3,(a0)+
	addq.w	#1,d5
	cmp.w	#8,d5
	blo.s	.b
	addq.w	#1,d6
	cmp.w	#8,d6
	blo.s	.a
	addq.w	#8,d7
	cmp.w	#128,d7
	blo.s	.c
	rts

; mark_cell: d7.w = a cell: listed as written (as the program's stores list them).  Keeps d0-d6, a0-a6.
mark_cell:
	move.l	a0,-(sp)
	lea	cell_dirty,a0
	tst.b	(a0,d7.w)
	bne.s	.out
	st	(a0,d7.w)
	move.l	cell_ptr,a0
	move.w	d7,(a0)+
	move.l	a0,cell_ptr
.out:	move.l	(sp)+,a0
	rts

; ----------------------------------------------------------------------------------------------------------------------
; render_tiles: the listed cells composed into the clean screen and listed for each display buffer.  The first time,
; after a block copy into the video RAM and after the background changed: every cell.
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
.cell:	move.w	(a3)+,d7
	lea	cell_dirty,a2
	clr.b	(a2,d7.w)
	movem.l	a3-a4,-(sp)
	bsr	tile_changed
	movem.l	(sp)+,a3-a4
	cmp.l	a4,a3
	blo.s	.cell
.out:	rts
.full:	sf	tiles_full
	sf	tiles_all
	lea	cell_dirty,a0		; (the list emptied)
	move.w	#1024/4-1,d0
.cd:	clr.l	(a0)+
	dbf	d0,.cd
	move.l	#cell_list,cell_ptr
	move.w	#64,d7			; (rows 2-29)
.fc:	move.w	d7,-(sp)
	bsr	tile_changed
	move.w	(sp)+,d7
	addq.w	#1,d7
	cmp.w	#30*32,d7
	blo.s	.fc
	rts

; tile_changed: d7.w = the cell (ty * 32 + tx).  Its character (baked on first use) composed over bg_img into the
; clean screen, the cell listed for the buffers (when shown).  d7 kept.
tile_changed:
	move.w	d7,d2
	add.w	d2,d2
	add.w	d2,d2
	lea	cell_off,a0
	move.l	(a0,d2.w),d2
	bmi	.out			; (not shown)
	move.l	buf_base+NBUF*4,a1
	add.l	d2,a1			; the cell's first byte in the clean screen
	move.l	buf_base+(NBUF+1)*4,a5
	add.l	d2,a5			; in bg_img
	lea	Z_RAM+$9000,a0
	moveq	#0,d3			; the key: code << 4 | colour
	move.b	(a0,d7.w),d3		; code
	lea	Z_RAM+$9400,a0
	move.b	(a0,d7.w),d0		; colour RAM
	btst	#4,d0
	beq.s	.k
	bset	#8,d3
.k:	lsl.w	#4,d3
	moveq	#15,d4
	and.b	d0,d4
	or.w	d4,d3
	lea	tile_col,a0		; (col_cells: the cell moves to its colour's bitmap)
	move.b	(a0,d7.w),d0
	cmp.b	d0,d4
	beq.s	.samec
	move.b	d4,(a0,d7.w)
	lea	col_cells,a0
	move.w	d7,d5
	lsr.w	#3,d5
	tst.b	d0
	bmi.s	.newc
	ext.w	d0
	lsl.w	#7,d0
	add.w	d5,d0
	bclr	d7,(a0,d0.w)		; (bclr / bset on memory: the bit number modulo 8)
.newc:	move.w	d4,d0
	lsl.w	#7,d0
	add.w	d5,d0
	bset	d7,(a0,d0.w)
.samec:	lea	col_epoch,a0
	move.b	(a0,d4.w),d4		; the colour's epoch
	lea	chr_ok,a0
	cmp.b	(a0,d3.w),d4
	beq.s	.baked
	move.b	d4,(a0,d3.w)
	bsr	bake_chr
.baked:	moveq	#0,d4
	move.w	d3,d4
	lsl.l	#6,d4
	lea	chr_bake,a0
	add.l	d4,a0
	rept	8
	movep.l	(REPTN*LB)(a5),d0
	and.l	(a0)+,d0
	or.l	(a0)+,d0
	movep.l	d0,(REPTN*LB)(a1)
	endr
	; listed for each display buffer
	lea	dl_flag,a0
	lea	dl_n,a1
	lea	dl_list,a2
	moveq	#NBUF-1,d1
.lb:	tst.b	(a0,d7.w)
	bne.s	.nl
	st	(a0,d7.w)
	move.w	(a1),d2
	add.w	d2,d2
	move.w	d7,(a2,d2.w)
	addq.w	#1,(a1)
.nl:	lea	1024(a0),a0
	addq.l	#2,a1
	lea	2048(a2),a2
	dbf	d1,.lb
.out:	rts

; bake_chr: d3.w = the key.  chr_bake + key * 64: per row the keep mask (the background's bits in all four plane
; bytes) and the four plane bytes (plane 0 first: movep.l longs).  Keeps d3, d7, a1, a5.
bake_chr:
	movem.l	d3/d7/a1/a5,-(sp)
	move.w	d3,d0
	lsr.w	#4,d0			; code
	mulu	#24,d0
	lea	bj_chr,a2
	add.l	d0,a2
	moveq	#15,d0
	and.w	d3,d0
	lsl.w	#3,d0
	lea	pen_idx,a3
	add.w	d0,a3			; the colour's 8 pens' indices
	moveq	#0,d0
	move.w	d3,d0
	lsl.l	#6,d0
	lea	chr_bake,a4
	add.l	d0,a4
	moveq	#7,d6
.row:	move.b	(a2)+,d1		; the pens' bits 0-2
	move.b	(a2)+,d2
	move.b	(a2)+,d4
	moveq	#0,d5			; the opaque mask
	move.l	d5,a5			; (the 4 planes: a byte each in a long, plane 0 the high byte)
	moveq	#7,d3
.px:	moveq	#0,d0
	add.b	d4,d4
	addx.b	d0,d0
	add.b	d2,d2
	addx.b	d0,d0
	add.b	d1,d1
	addx.b	d0,d0
	move.l	a5,d7
	add.l	d7,d7			; (every byte shifted: the carries out of each byte are cleared below)
	and.l	#$FEFEFEFE,d7
	add.b	d5,d5
	tst.b	d0
	beq.s	.tr
	addq.b	#1,d5
	move.b	(a3,d0.w),d0
	lsr.b	#1,d0
	bcc.s	.b1
	bset	#24,d7
.b1:	lsr.b	#1,d0
	bcc.s	.b2
	bset	#16,d7
.b2:	lsr.b	#1,d0
	bcc.s	.b3
	bset	#8,d7
.b3:	lsr.b	#1,d0
	bcc.s	.tr
	bset	#0,d7
.tr:	move.l	d7,a5
	dbf	d3,.px
	not.b	d5			; the keep mask in all four bytes
	move.b	d5,d0
	lsl.w	#8,d0
	move.b	d5,d0
	move.w	d0,d5
	swap	d5
	move.w	d0,d5
	move.l	d5,(a4)+
	move.l	a5,(a4)+
	dbf	d6,.row
	movem.l	(sp)+,d3/d7/a1/a5
	rts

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
	lea	(a2,d0.l),a0
	lea	(a3,d0.l),a1
	rept	8
	movep.l	(REPTN*LB)(a0),d1
	movep.l	d1,(REPTN*LB)(a1)
	endr
	dbf	d6,.c
.out:	rts

; ----------------------------------------------------------------------------------------------------------------------
; restore_damage: the buffer's last sprite rectangles from the clean screen (HOG passes of at most 32 words; the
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
; draw_sprites: entries 31 down to 8 ($9800 + 4 n: code, attributes, y, x), the last on top; the pairs between the two
; control latches are 32 x 32 (the even entry drawn, the odd one skipped)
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
	moveq	#15,d0			; the large pairs: lo < pair <= hi
	and.b	Z_RAM+$9A00,d0
	moveq	#15,d1
	and.b	Z_RAM+$9A01,d1
	cmp.b	d1,d0
	bls.s	.ord
	exg	d0,d1
.ord:	move.w	d0,lg_lo
	move.w	d1,lg_hi
	bsr	held_regs
	moveq	#31,d0
.ent:	move.w	d0,spr_cur
	move.w	d0,d3
	lsr.w	#1,d3			; the pair
	moveq	#0,d6			; (large: 0 / 1)
	cmp.w	lg_lo,d3
	bls.s	.small
	cmp.w	lg_hi,d3
	bhi.s	.small
	btst	#0,d0
	bne	.next			; (the odd entry of a large pair: skipped)
	moveq	#1,d6
.small:	lea	Z_RAM+$9800,a0
	add.w	d0,d0
	add.w	d0,d0
	add.w	d0,a0
	moveq	#0,d3
	moveq	#0,d5
	moveq	#0,d7
	move.w	d6,cell_big
	move.b	(a0),d6			; code
	move.b	1(a0),d7		; attributes
	move.b	2(a0),d3		; y
	move.b	3(a0),d5		; x: picture Y
	sub.w	#17,d3			; picture X
	; the shape: 16x16 code << 2 | flip x << 1 | flip y; 32x32 1024 + (code & 63) << 3 | flip x << 2 | flip y << 1 | half
	moveq	#0,d0			; (d1, d2, d4 and a1-a6 are the generated code's held registers)
	btst	#6,d7
	beq.s	.fx
	moveq	#2,d0
.fx:	btst	#7,d7
	beq.s	.fy
	addq.w	#1,d0
.fy:	and.w	#15,d7			; the colour << 11
	ror.w	#5,d7
	tst.w	cell_big
	bne.s	.big
	and.w	#$FF,d6
	lsl.w	#2,d6
	or.w	d0,d6
	or.w	d7,d6
	move.w	d6,cell_key
	bsr	draw_one
	bra.s	.next
.big:	and.w	#63,d6
	lsl.w	#3,d6
	add.w	d0,d0
	or.w	d0,d6
	add.w	#1024,d6
	or.w	d7,d6
	move.w	d6,cell_key
	move.w	d3,-(sp)
	move.w	d5,-(sp)
	bsr	draw_one		; (the left half)
	move.w	(sp)+,d5
	move.w	(sp)+,d3
	add.w	#16,d3
	move.w	cell_key,d6
	addq.w	#1,d6			; (the right half)
	move.w	d6,cell_key
	bsr	draw_one
.next:	move.w	spr_cur,d0
	subq.w	#1,d0
	cmp.w	#8,d0
	bhs	.ent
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

; draw_one: d3 = picture X, d5 = picture Y, cell_key = colour << 11 | shape.  The generated path (tools/assets.py:
; engine/sprite_programs.py) with the held registers; unprepared shapes and 64 KB crossings go to draw_cell (the row
; path).  d0 d3 d5-d7 a0 used.
draw_one:
	cmp.w	#-16,d3
	ble	.out
	cmp.w	#224,d3
	bge	.out
	cmp.w	#DMG_MAX,spr_n
	bhs	.out
	move.w	d3,cell_x
	move.w	cell_key,d6
	if REN_GEN=0
	bra	.slow
	endc
	bsr	find_slot		; the slot baked with the colour's indices (none: the row path bakes it)
	beq	.slow
	move.l	a0,cell_slot
	move.l	(a0),d6			; its shape's record (0: no generated code)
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
	asr.w	#4,d3
	lsl.w	#3,d3			; the first word's byte in the line
	move.w	d5,d0
	add.w	d0,d0
	add.w	d0,d0
	lea	line_off,a0
	move.l	(a0,d0.w),d0
	add.w	d3,d0			; the offset in the buffer
	move.l	draw_base,d3
	add.l	d0,d3			; the destination
	cmp.w	#$FFFF-31*LB-16,d3	; (the code steps the low word: no 64 KB crossing)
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
.slow:	movem.l	d1-d2/d4/a1-a6,-(sp)	; the row path (it lists its damage itself)
	move.w	cell_key,d2
	move.w	cell_x,d3
	move.w	d5,d4
	bsr	draw_cell
	movem.l	(sp)+,d1-d2/d4/a1-a6
	rts

; draw_cell: d2 = the key, d3 = picture X (-15 .. 223), d4 = picture Y.  Bakes it on a miss (or with old colours),
; clips it at the edges, draws it a HOG pass a row, lists its damage.
draw_cell:
	move.w	d2,cell_key
	move.w	d3,cell_x
	move.w	d4,cell_y
	bsr	sprite_baked		; a0 = the slot
	lea	20(a0),a0		; (its header: the shape record, the aligned plane words' address, the indices, the next)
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
.l:	cmp.w	#LEFT+224-16,d0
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
	addq.w	#1,spr_n		; the damage: the offset, the words a line, the shape's rows
	move.l	dmg_ptr,a1
	move.l	d1,(a1)+
	move.w	d4,(a1)+
	move.w	cell_key,d0		; (the shape's rows: 16, a 32 x 32 half 32)
	and.w	#$7FF,d0
	cmp.w	#1024,d0
	blo.s	.r16
	moveq	#32,d0
	bra.s	.rn
.r16:	moveq	#16,d0
.rn:	move.w	d0,(a1)+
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

; find_slot: d6 = the key (colour << 11 | shape) -> a0 = its slot baked with the colour's current pen indices, Z
; clear; Z set: none.  Uses d0, d7 (and a0).
find_slot:
	moveq	#0,d0
	move.w	d6,d0
	lsl.l	#2,d0
	lea	sc_index,a0
	move.l	(a0,d0.l),d7
	beq.s	.out
	moveq	#0,d0			; the colour's indices
	move.w	d6,d0
	lsr.w	#8,d0
	and.w	#$F8,d0			; (colour * 8)
	movem.l	d1-d2,-(sp)
	lea	pen_idx,a0
	move.l	(a0,d0.w),d1
	move.l	4(a0,d0.w),d2
.walk:	move.l	d7,a0
	cmp.l	8(a0),d1
	bne.s	.next
	cmp.l	12(a0),d2
	beq.s	.hit
.next:	move.l	16(a0),d7
	bne.s	.walk
	movem.l	(sp)+,d1-d2		; (Z set)
.out:	rts
.hit:	movem.l	(sp)+,d1-d2
	moveq	#1,d0			; (Z clear)
	rts

; sprite_baked: d2 = the key -> a0 = the slot baked with the colour's current pen indices (a new variant baked when
; none is: up to SC_WAYS a key, then the chain's last one baked again).  Keeps d5-d7.
sprite_baked:
	move.l	d6,-(sp)
	move.w	d2,d6
	bsr	find_slot
	movem.l	(sp)+,d6		; (movem: the flags stay)
	bne.s	.got
	lea	sc_index,a1
	moveq	#0,d0
	move.w	d2,d0
	lsl.l	#2,d0
	add.l	d0,a1			; the key's chain
	moveq	#0,d1			; its length
	move.l	(a1),d0
	beq.s	.new
.len:	move.l	d0,a0
	addq.w	#1,d1
	move.l	16(a0),d0
	bne.s	.len
	cmp.w	#SC_WAYS,d1
	bhs.s	.bake			; (the chain's last variant baked again)
.new:	move.w	sc_used,d1
	cmp.w	#SC_SLOTS,d1
	blo.s	.room
	movem.l	d2/d5-d7/a1,-(sp)	; (full: all again from now on; what is drawn stays)
	bsr	cache_flush
	movem.l	(sp)+,d2/d5-d7/a1
	moveq	#0,d1
.room:	addq.w	#1,sc_used
	mulu	#SC_SIZE,d1
	lea	sc_data,a0
	add.l	d1,a0
	move.l	(a1),16(a0)		; (the new variant first in the chain)
	move.l	a0,(a1)
.bake:	movem.l	d2-d7/a0-a6,-(sp)
	bsr	bake_sprite
	movem.l	(sp)+,d2-d7/a0-a6
.got:	rts

; bake_sprite: d2 = the key (colour << 11 | shape), a0 = the slot.  The shape's record, the aligned plane words'
; address, the colour's 8 pen indices, (the next variant: kept), n, (row * 160, mask << 16) for the opaque rows in bj_order's order, then their 4 plane
; words, then the same aligned.  bj_spr / bj_big: the turned images' three pen plane words a row (flip y: the second
; variant; flip x: the rows from the last).
bake_sprite:
	move.w	d2,d0			; the colour's pens' indices
	lsr.w	#8,d0
	and.w	#$F8,d0			; (colour * 8)
	lea	pen_idx,a2
	add.w	d0,a2
	move.l	(a2),8(a0)		; (the variant's indices)
	move.l	4(a2),12(a0)
	move.w	d2,d4
	and.w	#$7FF,d4		; the shape
	cmp.w	#1024,d4
	bhs.s	.lg
	move.w	d4,d0			; 16 x 16: code << 2 | fx << 1 | fy
	lsr.w	#2,d0
	add.w	d0,d0
	btst	#0,d4
	beq.s	.n1
	addq.w	#1,d0
.n1:	mulu	#96,d0
	lea	bj_spr,a1
	add.l	d0,a1
	moveq	#6,d3			; (the bytes a row)
	moveq	#16,d5			; the rows
	btst	#1,d4
	sne	d6			; (flip x)
	bra.s	.go
.lg:	move.w	d4,d0			; 32 x 32 half: 1024 + code << 3 | fx << 2 | fy << 1 | half
	sub.w	#1024,d0
	move.w	d0,d1
	lsr.w	#3,d0			; code
	add.w	d0,d0
	btst	#1,d1
	beq.s	.n2
	addq.w	#1,d0
.n2:	mulu	#384,d0
	lea	bj_big,a1
	add.l	d0,a1
	btst	#0,d1
	beq.s	.n3
	addq.l	#6,a1			; (the right half's words)
.n3:	moveq	#12,d3
	moveq	#32,d5
	btst	#2,d1
	sne	d6
.go:	move.w	d5,bake_n
	move.w	d3,bake_step
	move.b	d6,bake_fx
	lea	bake_rows,a3		; n x (mask, 4 planes)
	sub.l	a5,a5			; the row
.row:	move.w	a5,d0
	tst.b	bake_fx
	beq.s	.nfx
	move.w	bake_n,d0
	subq.w	#1,d0
	sub.w	a5,d0			; (flip x: the rows from the last)
.nfx:	mulu	bake_step,d0
	movem.w	(a1,d0.w),d3-d5		; the pens' bits 0-2
	lea	bake_pix,a4		; the 16 pixels' indices ($FF: transparent)
	moveq	#15,d1
.px:	moveq	#0,d0
	add.w	d5,d5
	addx.w	d0,d0
	add.w	d4,d4
	addx.w	d0,d0
	add.w	d3,d3
	addx.w	d0,d0
	tst.w	d0
	beq.s	.t0
	move.b	(a2,d0.w),(a4)+
	dbf	d1,.px
	bra.s	.pd
.t0:	st	(a4)+
	dbf	d1,.px
.pd:	lea	bake_pix,a4		; packed: the opaque mask, the 4 planes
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
	cmp.w	bake_n,a5
	bne	.row
	; the slot: the shape's record (bj_shapes), the aligned plane words' address, the epoch (set above), the opaque
	; rows in bj_order's order (grouped by mask: the generated code's order), their plane words, the same aligned
	moveq	#0,d0
	move.w	d2,d0
	and.w	#$7FF,d0
	move.w	d0,d1
	add.w	d1,d1
	add.w	d1,d1
	lea	bj_shapes,a4
	move.l	(a4,d1.w),(a0)+
	move.l	a0,a5			; (the aligned plane words' address: below)
	lea	16(a0),a0		; (the indices and the next variant: set and kept)
	lsl.l	#5,d0			; (bj_order: 32 bytes a shape)
	lea	bj_order,a4
	add.l	d0,a4
	moveq	#0,d0			; n
.cnt:	cmp.w	#SC_ROWS,d0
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
	include	"bj_assets.s"
bj_chr:		incbin	"bj_chr.bin"
bj_bgpairs:	incbin	"bj_bgpairs.bin"
bj_spr:		incbin	"bj_spr.bin"
bj_big:		incbin	"bj_big.bin"
bj_bgmap:	incbin	"bj_bgmap.bin"
bj_order:	incbin	"bj_order.bin"
bj_sstream:	incbin	"bj_sstream.bin"
	even
bj_maps:	incbin	"bj_maps.bin"
	even

	section bss,bss
	even
buf_base:	ds.l	NBUF+2
draw_base:	ds.l	1
dmg_ptr:	ds.l	1
cur_map:	ds.l	1
pen_dirty:	ds.l	4
pal_shadow:	ds.w	128		; the palette RAM pairs the pens' indices were taken from		; the pens whose index changed this picture (pen 8 k + b: bit 7 - b of byte k)
shown_pal:	ds.w	16
black_pal:	ds.w	16
cur_pal:	ds.w	16
buf_pal:	ds.w	16*NBUF
shown_idx:	ds.w	1
prev_idx:	ds.w	1
draw_idx:	ds.w	1
pic_shown:	ds.w	1
spr_n:		ds.w	1
spr_cur:	ds.w	1
lg_lo:		ds.w	1
lg_hi:		ds.w	1
cell_big:	ds.w	1
cell_x:		ds.w	1
cell_y:		ds.w	1
cell_mode:	ds.w	1
cell_key:	ds.w	1
cell_slot:	ds.l	1
last_mode:	ds.w	1
sc_used:	ds.w	1
cur_table:	ds.w	1
cur_bg:		ds.w	1
col_dirty:	ds.w	1
bake_n:		ds.w	1
bake_step:	ds.w	1
dmg_n:		ds.w	NBUF
dl_n:		ds.w	NBUF
frame_ready:	ds.b	1
tiles_full:	ds.b	1
bake_fx:	ds.b	1
	even
pen_idx:	ds.b	128			; the pens' STE indices
bg_ptab:	ds.l	16*64			; per colour and pixel pair: the planes' bits (bg_tables)
col_epoch:	ds.b	16
tile_col:	ds.b	1024			; per cell: the colour it was composed with ($FF: none)
col_cells:	ds.b	16*128			; per colour: a bit per cell composed with it			; per colour: its bakes' epoch (bumped when one of its pens' index changes)
dmg_list:	ds.b	NBUF*DMG_MAX*8		; per buffer: (offset.l, words a line.w, lines.w) a sprite
line_off:	ds.l	256+32			; the offset of picture line Y in a buffer
cell_off:	ds.l	1024
dl_flag:	ds.b	NBUF*1024
dl_list:	ds.w	NBUF*1024
bake_rows:	ds.w	SC_ROWS*5
bake_pix:	ds.b	16
sc_index:	ds.l	SC_KEYS			; per key: its slot (0: not baked)
sc_data:	ds.b	SC_SLOTS*SC_SIZE
chr_ok:		ds.b	CHR_KEYS		; per character key: the colour's epoch it was baked with (0: never)
chr_bake:	ds.b	CHR_KEYS*64		; per key: 8 rows of the keep mask and the 4 plane bytes
	ifd BUF_PAD
	ds.b	BUF_PAD			; (-D BUF_PAD=n: the buffers n bytes further, to compare builds at one layout)
	endc
	cnop	0,256
buffers:	ds.b	(NBUF+2)*BUFSZ
	section text,code
