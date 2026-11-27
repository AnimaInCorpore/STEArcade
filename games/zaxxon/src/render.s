; Zaxxon's picture on the STE (included by zaxxon.s).
;
; The arcade's screen is turned as MAME's ROT90 turns it (tools/assets.py): the picture is 224 x 256, picture pixel
; (X, Y) the raw pixel (x = Y, y = 239 - X), centred in the 320-pixel screen: black side bands of 48 pixels (the
; picture's edges lie on 16-pixel group boundaries), borders open (engine/rt/borders.s, PIC_TOP 10, PIC_LINES 256).
; Two palettes (zx_pal0 / zx_pal1: the background colour bank $FFFA), each 16 colours; a bank switch is a palette
; switch (one colour index per background value, sprite pen and character pen for both banks).
;
; Buffers of BL lines x 160 bytes: GUARD lines above the picture (whole sprites, MAME's wrap at the top), its 256,
; GUARD below; the display starts PIC_TOP lines above the picture.  Three display buffers and F, the character layer
; composed over black (render_tiles: the cells the program changed, cell_list) with its opacity mask (omask: per
; picture line 14 words, a bit per pixel).
;
; The background is not a scrolled ring: MAME's background is a 4096-line pixmap read with a shear (each raw line
; one pixel further per two lines), so the picture's background moves two pixels across and one line down per
; position step, wraps every 256 lines, and the character layer masks it into a diagonal band (opaque black chars).
; A hardware ring would need its side bands blackened and twin columns and lines kept for every step: masked strips of
; all 512 lines in every ring at every step (~50k cycles a ring and step).  Here the strip is sheared once
; (tools/assets.py: zx_strip, 256 lines of 4352 pixels) and each picture copies it into the character layer's
; transparent runs only (per picture line a list of runs, made again for the lines of changed cells): a Blitter pass
; a run (HOP 2, OP 3, the end masks at the run's ends, the skew of the window's x), at most 32 words a pass.
;
; A buffer is brought to the new picture: its last sprites' rectangles copied back from F, the cells listed for it
; copied from F (movep.l), the background into the runs (or F's black there once while the background is off), then
; the sprites (offset $7C first: offset 0 on top, MAME's order; each 32 x 32 sprite as two 16-pixel halves) and over
; each sprite half the character layer's opaque pixels again (F through omask: a masked one-word pass where a sprite
; word meets opaque pixels: the characters are drawn over the sprites); the buffer is published for the next VBL.
;
; Sprites: an entry (y $A000 + o, code $A001 + o: bit 6 flip x, bit 7 flip y, colour $A002 + o, x $A003 + o) is the
; 32 x 32 picture square at X = 208 - find_minimum_y(y), Y = find_minimum_x(x) (zx_sy, zx_sx), and as MAME draws it
; again 256 lines up and 256 pixels to the right (its wrap).  A half (code, flips, colour, half) is baked on first use
; into a slot of the sprite cache: its opaque rows in the generated order (zx_order: grouped by mask), each with its
; line offset and mask, then their four plane words, then the same aligned (engine/sprite_programs.py align_of).  A
; half whose shape the coverage drew runs its generated routine (zx_shapes; engine/sprite_programs.py: rows grouped by
; mask, a one- or two-word pass a row as stefastbobs2 chooses it, end masks and control words from zx_sstream); across
; a side edge the clipped variants draw only the inner word (AGENTS.md: the edges are group-aligned); other shapes and
; 64 KB crossings take the row path (a pass a row).  Top and bottom: whole into the guard lines.

	ifnd REN_RUNCODE
REN_RUNCODE = 1				; 1: the background's runs as generated code (gen_runs); 0: interpreted (A/B)
	endc
	ifnd REN_GEN
REN_GEN = 1				; 1: the generated shape code and per-shift streams (tools/assets.py sprite_programs)
	endc
LB = 160
GUARD = 32
BL = GUARD+256+GUARD			; buffer lines
BUFSZ = BL*LB
NBUF = 3
PIC0 = GUARD*LB				; the picture's line 0 in a buffer
SHOW0 = (GUARD-PIC_TOP)*LB		; the video base's offset
LEFT = 48				; the picture's left edge (screen x)
STRIP_LB = 2176				; the strip's bytes a line (4352 pixels)
MAXRUN = 32				; transparent runs a line (26 the most seen)
RUN_SZ = 16				; a run: dst byte offset, source group byte, END1, END3, X count, DYI, table index, two passes
RUNLINE = 4+MAXRUN*RUN_SZ		; per line: the count, the overflow flag, the runs
SC_SLOTS = 400				; sprite cache slots
SC_SIZE = 8+2+32*6+32*8+32*8		; the shape record, the aligned plane words' address, n, (row * 160, mask << 16) a row, the 4 plane words a row, the same aligned
DMG_MAX = 32*4*2+8			; sprite halves a picture (with MAME's wrap copies)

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
; init_render: the buffers and F black, the caches empty, the cells all to be drawn, the palettes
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
	moveq	#NBUF,d0		; (buffers 0-2, then F)
.bb:	move.l	a0,(a1)+
	add.l	#BUFSZ,a0
	dbf	d0,.bb
	clr.w	shown_idx
	move.w	#-1,prev_idx
	clr.b	frame_ready
	sf	gen_ok
	sf	gen_pending
	st	tiles_full
	move.l	#cell_list,cell_ptr
	clr.b	tiles_all
	bsr	cache_flush
	lea	omask,a0		; (all transparent: the first picture draws every cell)
	move.w	#256*14/2-1,d0
.om:	clr.l	(a0)+
	dbf	d0,.om
	lea	line_dirty,a0
	move.w	#256/4-1,d0
.ld:	move.l	#$01010101,(a0)+
	dbf	d0,.ld
	st	runs_dirty
	lea	band_groups,a0
	moveq	#32/2-1,d0
.bg:	clr.l	(a0)+
	dbf	d0,.bg
	lea	vcopy,a0
	move.w	#1024/4-1,d0
.vc:	move.l	#-1,(a0)+
	dbf	d0,.vc
	clr.w	dl_n
	clr.w	dl_n+2
	clr.w	dl_n+4
	clr.w	dmg_n
	clr.w	dmg_n+2
	clr.w	dmg_n+4
	clr.l	band_black		; (bytes 0-2: per buffer, the runs black from F)
	move.b	#-1,fg_seen
	lea	pal_ptr,a0
	move.l	#zx_pal0,(a0)+
	move.l	#zx_pal0,(a0)+
	move.l	#zx_pal0,(a0)+
	lea	zx_pal0,a0
	lea	shown_pal,a1
	lea	black_pal,a2
	moveq	#15,d0
.pal:	move.w	(a0)+,(a1)+
	clr.w	(a2)+
	dbf	d0,.pal
	lea	line_off,a0		; picture line Y's offset in a buffer (Y = -GUARD .. 255 + GUARD)
	move.l	#PIC0-GUARD*LB,d0
	move.w	#BL-1,d1
.lo:	move.l	d0,(a0)+
	add.l	#LB,d0
	dbf	d1,.lo
	; the video base: buffer 0
	move.l	buf_base,d0
	add.l	#SHOW0,d0
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	rts

cache_flush:
	lea	sc_index,a0
	move.w	#16384/4-1,d0
.c:	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	clr.l	(a0)+
	dbf	d0,.c
	clr.w	sc_used
	rts

; ======================================================================================================================
; vbl_video: the published buffer shown from the next frame on (the video base is read at the frame's start), with
; its background colour bank's palette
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
	add.w	d1,d1
	add.w	d1,d1
	lea	buf_base,a0
	move.l	(a0,d1.w),d0
	add.l	#SHOW0,d0
	move.l	d0,-(sp)
	move.b	1(sp),$ffff8201.w
	move.b	2(sp),$ffff8203.w
	move.b	3(sp),$ffff820d.w
	addq.l	#4,sp
	lea	pal_ptr,a0
	move.l	(a0,d1.w),a0
	lea	shown_pal,a1
	movem.l	(a0),d0-d1
	movem.l	d0-d1,(a1)
	movem.l	8(a0),d0-d1
	movem.l	d0-d1,8(a1)
	movem.l	16(a0),d0-d1
	movem.l	d0-d1,16(a1)
	movem.l	24(a0),d0-d1
	movem.l	d0-d1,24(a1)
	addq.w	#1,pic_shown
.out:	movem.l	(sp)+,d0-d1/a0-a1
	rts

; ======================================================================================================================
; render_frame: the character layer into F, then a free buffer brought to the arcade frame's picture and published
; ======================================================================================================================
render_frame:
	movem.l	d0-d7/a0-a6,-(sp)
	bsr	render_tiles
	bsr	make_runs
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
	lea	pal_ptr,a0		; the palette of the colour bank ($FFFA)
	move.l	#zx_pal0,d1
	btst	#0,Z_RAM+$FFFA
	beq.s	.p0
	move.l	#zx_pal1,d1
.p0:	move.l	d1,(a0,d0.w)
	bsr	restore_damage
	bsr	copy_cells
	bsr	background
	bsr	draw_sprites
	move.w	draw_idx,d0
	addq.b	#1,d0
	move.b	d0,frame_ready
	addq.w	#1,pic_count
	movem.l	(sp)+,d0-d7/a0-a6
	rts

; ----------------------------------------------------------------------------------------------------------------------
; render_tiles: the cells the program wrote (cell_list) against vcopy; each changed cell drawn into F, its opacity into
; omask, listed for each display buffer.  The first time, after a block copy and after a change of the character colour
; bank ($FFF1): every cell.
; ----------------------------------------------------------------------------------------------------------------------
render_tiles:
	moveq	#0,d0
	btst	#0,Z_RAM+$FFF1
	sne	d0
	cmp.b	fg_seen,d0
	beq.s	.same_bank
	move.b	d0,fg_seen
	st	tiles_full
.same_bank:
	tst.b	tiles_full
	bne	.full
	tst.b	tiles_all
	bne	.full
	move.l	cell_ptr,a4
	lea	cell_list,a3
	cmp.l	a3,a4
	beq.s	.out
	move.l	a3,cell_ptr
.cell:	move.w	(a3)+,d7		; a written cell: changed?
	lea	cell_dirty,a2
	clr.b	(a2,d7.w)
	lea	Z_RAM+$8000,a5
	lea	vcopy,a6
	move.b	(a5,d7.w),d1
	cmp.b	(a6,d7.w),d1
	beq.s	.nc
	move.b	d1,(a6,d7.w)
	movem.l	a3-a4,-(sp)
	bsr	cell_changed
	movem.l	(sp)+,a3-a4
.nc:	cmp.l	a4,a3
	blo.s	.cell
.out:	rts
.full:	sf	tiles_full
	sf	tiles_all
	lea	cell_dirty,a0		; (the list emptied)
	move.w	#1024/4-1,d0
.cd:	clr.l	(a0)+
	dbf	d0,.cd
	move.l	#cell_list,cell_ptr
	moveq	#0,d7
.fc:	lea	Z_RAM+$8000,a5
	lea	vcopy,a6
	move.b	(a5,d7.w),d1
	move.b	d1,(a6,d7.w)
	move.w	d7,-(sp)
	bsr	cell_changed
	move.w	(sp)+,d7
	addq.w	#1,d7
	cmp.w	#1024,d7
	blo.s	.fc
	rts

; cell_changed: d7.w = the cell (native row * 32 + column), d1.b = its code.  Drawn into F (the colour code
; zx_cellcol, the character bank's pen map zx_cpen), its rows' opacity into omask (the lines' runs to be made again
; where it changed), listed for each display buffer.  Native row r (raw y / 8) is picture X 232 - 8 r (rows 2-29
; shown), column c picture Y 8 c.
cell_changed:
	move.w	d7,cc_cell
	move.w	d7,d2
	lsr.w	#5,d2			; r
	cmp.w	#2,d2
	blo	.out
	cmp.w	#29,d2
	bhi	.out
	moveq	#31,d3
	and.w	d7,d3			; c
	move.w	#232,d4
	lsl.w	#3,d2
	sub.w	d2,d4			; X (a multiple of 8)
	move.w	d4,d5
	lsr.w	#4,d5			; the omask word (0-13)
	add.w	d5,d5
	moveq	#8,d6
	and.w	d4,d6			; the byte: 0 high (even), 8 low (odd)
	lsr.w	#3,d6
	add.w	d6,d5			; omask byte offset in its line: word * 2 + (low ? 1 : 0)
	move.w	d5,cc_obyte
	move.w	d3,d0			; F's byte: PIC0 + 8c * LB + ((48 + X) >> 4) * 8 + low
	lsl.w	#3,d0
	mulu	#LB,d0
	add.l	#PIC0,d0
	move.w	d4,d2
	add.w	#LEFT,d2
	lsr.w	#4,d2
	lsl.w	#3,d2
	add.w	d2,d0
	add.w	d6,d0
	move.l	buf_base+NBUF*4,a1
	add.l	d0,a1			; the cell's first byte in F
	move.l	d0,cc_off
	moveq	#0,d0			; the pen map: bank * 64 + colour * 4
	lea	zx_cellcol,a0
	move.b	(a0,d7.w),d0
	lsl.w	#2,d0
	tst.b	fg_seen
	beq.s	.b0
	add.w	#64,d0
.b0:	lea	zx_cpen,a0
	add.w	d0,a0
	move.b	1(a0),d4		; the indices of pixels 1, 2, 3
	move.b	2(a0),d5
	move.b	3(a0),d6
	and.w	#$FF,d1
	lsl.w	#4,d1
	lea	zx_chars,a0
	add.w	d1,a0			; its 8 rows (bit 0, bit 1)
	move.w	d3,d0			; omask's first line: 8c
	lsl.w	#3,d0
	move.w	d0,cc_line
	mulu	#28,d0
	lea	omask,a2
	add.w	d0,a2
	add.w	cc_obyte,a2
	lea	line_dirty,a3
	add.w	cc_line,a3
	moveq	#0,d3			; (any opacity change)
	moveq	#7,d7
.row:	move.b	(a0)+,d0		; bit 0
	move.b	(a0)+,d1		; bit 1
	move.b	d0,d2
	or.b	d1,d2			; the opaque pixels
	cmp.b	(a2),d2
	beq.s	.so
	move.b	d2,(a2)
	st	(a3)
	moveq	#1,d3
.so:	lea	28(a2),a2
	addq.l	#1,a3
	movem.l	d3/d7,-(sp)
	; the planes: pixel 1 = b0 ~b1, 2 = ~b0 b1, 3 = b0 b1 -> each plane the ORed masks of the pixels whose index has
	; the plane's bit
	move.b	d0,d2
	not.b	d2
	and.b	d1,d2			; m2
	move.b	d1,d3
	not.b	d3
	and.b	d0,d3			; m1
	and.b	d1,d0			; m3
	moveq	#0,d7			; the plane
.pl:	moveq	#0,d1
	btst	d7,d4
	beq.s	.q1
	or.b	d3,d1
.q1:	btst	d7,d5
	beq.s	.q2
	or.b	d2,d1
.q2:	btst	d7,d6
	beq.s	.q3
	or.b	d0,d1
.q3:	move.b	d1,(a1)
	addq.l	#2,a1
	addq.w	#1,d7
	cmp.w	#4,d7
	bne.s	.pl
	lea	LB-8(a1),a1
	movem.l	(sp)+,d3/d7
	dbf	d7,.row
	tst.w	d3
	beq.s	.nb
	st	runs_dirty
	move.w	cc_line,d0		; the band's groups with opaque pixels (8 lines): made again
	lsr.w	#3,d0
	bsr	band_mask
.nb:	; listed for each display buffer
	move.w	cc_cell,d7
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

; band_mask: d0.w = an 8-line band (picture Y / 8): band_groups (a word: bit g set when a line of it has an opaque
; pixel in omask word g) made again.  d0-d3 a0 used.
band_mask:
	move.w	d0,d1
	lsl.w	#3,d1
	mulu	#28,d1
	lea	omask,a0
	add.w	d1,a0
	moveq	#0,d2			; the groups
	moveq	#13,d3
.g:	move.w	(a0),d1
	or.w	28(a0),d1
	or.w	56(a0),d1
	or.w	84(a0),d1
	or.w	112(a0),d1
	or.w	140(a0),d1
	or.w	168(a0),d1
	or.w	196(a0),d1
	beq.s	.n
	bset	d3,d2
.n:	addq.l	#2,a0
	dbf	d3,.g
	add.w	d0,d0
	lea	band_groups,a0
	move.w	d2,(a0,d0.w)		; (bit 13 - g: group g, read as such by over_sprite)
	rts

; ----------------------------------------------------------------------------------------------------------------------
; make_runs: the transparent runs of the lines whose opacity changed (line_dirty): per line the count, an overflow
; flag (more than MAXRUN: the whole width then, and F's opaque pixels copied back after), the runs (byte offset of the
; first destination word in the line, X0, width, END1, END3, words << 8 | X0 & 15)
; ----------------------------------------------------------------------------------------------------------------------
make_runs:
	tst.b	runs_dirty
	bne.s	.work
	tst.b	gen_pending		; (the runs unchanged for a picture: their code made now)
	beq	.out
	sf	gen_pending
	if REN_RUNCODE
	bra	gen_runs
	else
	rts
	endc
.work:	sf	runs_dirty
	sf	gen_ok			; (changing: the interpreted loop until they stay)
	st	gen_pending
	lea	line_dirty,a3
	lea	omask,a4
	lea	runs,a5
	moveq	#0,d7			; Y
.line:	tst.b	(a3,d7.w)
	beq	.next
	clr.b	(a3,d7.w)
	move.l	a5,a1
	clr.w	(a1)+			; the count
	clr.w	(a1)+			; the overflow
	moveq	#0,d6			; the runs so far
	moveq	#-1,d5			; the run's start (-1: in an opaque stretch)
	moveq	#0,d4			; X
	move.l	a4,a0
.word:	move.w	(a0)+,d0		; 16 pixels' opacity (MSB: the leftmost)
	cmp.w	#$FFFF,d0
	bne.s	.notfull
	tst.w	d5			; (all opaque: a run in progress ends)
	bmi.s	.adv
	bsr	.emit
	moveq	#-1,d5
	bra.s	.adv
.notfull:
	tst.w	d0
	bne.s	.bits
	tst.w	d5			; (all transparent: a run starts or goes on)
	bpl.s	.adv
	move.w	d4,d5
	bra.s	.adv
.bits:	moveq	#15,d3
.bit:	add.w	d0,d0
	bcs.s	.op
	tst.w	d5
	bpl.s	.bn
	move.w	d4,d5			; (a run starts)
	bra.s	.bn
.op:	tst.w	d5
	bmi.s	.bn
	bsr	.emit			; (a run ends)
	moveq	#-1,d5
.bn:	addq.w	#1,d4
	dbf	d3,.bit
	bra.s	.nw
.adv:	add.w	#16,d4
.nw:	cmp.w	#224,d4
	blo.s	.word
	tst.w	d5
	bmi.s	.end
	bsr	.emit
.end:	tst.w	2(a5)			; (overflow: one run of the whole width, F's opaque pixels again after it)
	beq.s	.cnt
	lea	4(a5),a1
	moveq	#0,d5
	move.w	#224,d4
	bsr.s	.put
	moveq	#1,d6
.cnt:	move.w	d6,(a5)
.next:	lea	28(a4),a4
	lea	RUNLINE(a5),a5
	addq.w	#1,d7
	cmp.w	#256,d7
	blo	.line
.out:	rts
	; .emit: the run d5 .. d4 - 1 into the line's list (a1); d6 counted (beyond MAXRUN: the overflow flag only)
.emit:	cmp.w	#MAXRUN,d6
	bhs.s	.ovf
	movem.l	d0-d3,-(sp)
	bsr.s	.put
	movem.l	(sp)+,d0-d3
	addq.w	#1,d6
	rts
.ovf:	move.w	#1,2(a5)
	rts
.put:	move.w	d5,d1			; the first destination word's byte: ((48 + X0) >> 4) * 8
	add.w	#LEFT,d1
	lsr.w	#4,d1
	lsl.w	#3,d1
	move.w	d1,(a1)+
	move.w	d5,d1			; the source's group byte from the window's: (X0 >> 4) * 8
	lsr.w	#4,d1
	lsl.w	#3,d1
	move.w	d1,(a1)+
	move.w	d4,d2
	sub.w	d5,d2			; w
	moveq	#15,d1
	and.w	d5,d1			; db = X0 & 15
	move.w	#$FFFF,d0
	lsr.w	d1,d0
	add.w	d1,d2			; e = db + w
	move.w	d2,d3
	subq.w	#1,d3
	and.w	#15,d3			; the last pixel's bit
	moveq	#15,d1
	sub.w	d3,d1
	move.w	#$FFFF,d3
	lsl.w	d1,d3			; END3
	move.w	d2,d1
	add.w	#15,d1
	lsr.w	#4,d1			; nd
	cmp.w	#1,d1
	bne.s	.two
	and.w	d3,d0
.two:	move.w	d0,(a1)+		; END1
	move.w	d3,(a1)+		; END3
	move.w	d1,(a1)+		; X count
	move.w	d1,d0			; DYI = 2 - 8 (nd - 1)
	subq.w	#1,d0
	lsl.w	#3,d0
	neg.w	d0
	addq.w	#2,d0
	move.w	d0,(a1)+
	moveq	#15,d0			; the table index (db << 4 | e & 15) * 4
	and.w	d5,d0
	lsl.w	#4,d0
	and.w	#15,d2
	or.w	d2,d0
	lsl.w	#2,d0
	move.w	d0,(a1)+
	moveq	#0,d0			; the passes - 1 (at most 256 bus cycles a pass: 4 x planes x (words + 2 end reads
	cmp.w	#6,d1			; + words + 1 with FXSR)): one of the 4 planes up to 6 words, two of 2 planes up to
	bls.s	.p1			; 14, four of one plane for 15
	moveq	#1,d0
	cmp.w	#14,d1
	bls.s	.p1
	moveq	#3,d0
.p1:	move.w	d0,(a1)+
	rts

; ----------------------------------------------------------------------------------------------------------------------
; background: the strip into every run of the picture's lines (bg enabled, $FFFB bit 0), or F into them once while it
; is off (band_black: the runs hold F's black).  The window: kx = (2 pos + 3856) & 4095, ky = -pos & 255 (pos: $FFF8,
; $FFF9 bits 0-2).  A run of X0, w: source pixel kx + X0 of strip line (Y + ky) & 255, destination 48 + X0 of line Y.
; The skew, FXSR / NFSR, the source's group step and Y increment come from the tables of k = kx & 15 (tools/assets.py
; bg_tables: zx_bgctl, zx_bgadj), indexed by the run's (db << 4 | e & 15); never FXSR with NFSR (Hatari's NFSR skips
; the last read and its shift: with FXSR the last word would take the word before).
; ----------------------------------------------------------------------------------------------------------------------
background:
	move.w	draw_idx,d0
	lea	band_black,a0
	btst	#0,Z_RAM+$FFFB
	bne.s	.on
	tst.b	(a0,d0.w)
	bne	.out
	st	(a0,d0.w)
	move.l	buf_base+NBUF*4,a4	; (off: F's runs, the same positions: k = 0, the window's group 3)
	add.l	#PIC0+LEFT/2,a4
	moveq	#-1,d5			; (no wrap)
	move.l	#LB,d3			; (the source's bytes a line)
	moveq	#0,d1			; k
	bra.s	.go
.on:	clr.b	(a0,d0.w)
	moveq	#0,d0
	move.b	Z_RAM+$FFF9,d0
	and.w	#7,d0
	lsl.w	#8,d0
	move.b	Z_RAM+$FFF8,d0		; pos
	move.w	d0,d6
	add.w	d6,d6
	add.w	#3856,d6
	and.w	#4095,d6		; kx
	move.w	d0,d5
	neg.w	d5
	and.w	#255,d5			; ky
	moveq	#15,d1
	and.w	d6,d1			; k
	lsr.w	#4,d6
	lsl.w	#3,d6			; kx's group byte
	lea	zx_strip,a4
	add.w	d6,a4
	move.l	a4,d6
	add.l	#256*STRIP_LB,d6	; (the wrap: past line 255)
	mulu	#STRIP_LB,d5
	add.l	d5,a4			; line ky
	move.l	d6,d5
	move.l	#STRIP_LB,d3
.go:	move.l	d3,bg_slb
	move.l	d5,bg_wrap
	move.w	d1,d0			; the tables of k
	lsl.w	#8,d0
	lea	zx_bgctl,a5
	add.w	d0,a5
	add.w	d0,d0
	add.w	d0,d0
	lea	zx_bgadj,a6
	add.w	d0,a6
	lea	B_HT.w,a2
	move.w	#$0203,$3a(a2)		; source, copy
	move.w	#8,$20(a2)		; SXI
	move.w	#8,$2e(a2)		; DXI
	move.w	#$FFFF,$2a(a2)		; END2
	move.l	draw_base,a3
	add.l	#PIC0,a3		; line Y's start
	tst.b	gen_ok			; the runs' generated code (gen_runs): a3 the line, a4 its source, a5 / a6 the
	beq.s	.loop			; tables of k, d2 the start, d3 the source's bytes a line, d4 the strip's, d5 the wrap
	moveq	#-$40,d2
	move.l	#256*STRIP_LB,d4
	jmp	run_code		; (its rts returns from background)
.loop:	move.l	#runs,d6
	moveq	#0,d7			; Y
.line:	move.l	d6,a1
	move.w	(a1),d4			; the runs
	beq	.nl
	addq.l	#4,a1
	subq.w	#1,d4
.run:	move.w	(a1),d0			; the destination word's byte
	lea	(a3,d0.w),a0
	move.l	a0,$32(a2)		; DST
	move.w	12(a1),d1		; the table index * 4
	move.w	2(a1),d0		; the source's group byte
	add.w	(a6,d1.w),d0		; (+ 8: the next group)
	lea	(a4,d0.w),a0
	move.l	a0,$24(a2)		; SRC
	move.w	10(a1),d0		; DYI
	move.w	d0,$30(a2)
	add.w	2(a6,d1.w),d0		; SYI: the reads' difference
	move.w	d0,$22(a2)
	move.w	4(a1),$28(a2)		; END1
	move.w	6(a1),$2c(a2)		; END3
	move.w	8(a1),$36(a2)		; X count
	lsr.w	#2,d1
	move.b	(a5,d1.w),$3d(a2)	; skew, FXSR, NFSR
	move.w	14(a1),d0		; the passes - 1
	bne.s	.two
	move.w	#4,$38(a2)
	move.b	#$C0,$3c(a2)
	lea	16(a1),a1
	dbf	d4,.run
	bra.s	.fix
.two:	moveq	#4,d1			; (the planes a pass: 4 / (passes))
	lsr.w	d0,d1
	cmp.w	#1,d0
	beq.s	.pp
	moveq	#1,d1
.pp:	move.w	d1,$38(a2)		; (the addresses run on from pass to pass)
	move.b	#$C0,$3c(a2)
	dbf	d0,.pp
	lea	16(a1),a1
	dbf	d4,.run
.fix:	move.l	d6,a1			; (overflow: the line's opaque pixels again from F)
	tst.w	2(a1)
	beq.s	.nl
	movem.l	d5-d7/a2-a6,-(sp)
	move.w	d7,d5
	moveq	#0,d3			; words 0-13
	moveq	#13,d4
	bsr	opaque_words
	movem.l	(sp)+,d5-d7/a2-a6
	move.w	#$0203,$3a(a2)
	move.w	#8,$20(a2)
	move.w	#8,$2e(a2)
	move.w	#$FFFF,$2a(a2)
.nl:	add.l	#RUNLINE,d6
	lea	LB(a3),a3
	add.l	bg_slb,a4		; the next source line (the strip wraps after line 255)
	cmp.l	a4,d5
	bhi.s	.nw
	sub.l	#256*STRIP_LB,a4
.nw:	addq.w	#1,d7
	cmp.w	#256,d7
	blo	.line
.out:	rts

; ----------------------------------------------------------------------------------------------------------------------
; gen_runs: the runs of every line as 68000 code in run_code (made when the runs stayed unchanged for a picture;
; make_runs): per run the immediates of its entry (the destination and source group offsets, END1 / END3, the X and Y
; counts, DYI) and the k tables' entry by its index; END1, END3, DYI, X count, and SYI / the skew byte (by table index
; and DYI) written only when they differ from the run before (a Blitter pass keeps them; the Y count is written every
; pass).  Between lines with runs the destination line advances (lea) and the source line (add.l d3,a4 a line, then the
; wrap).  An overflowing line calls opaque_words as the loop does.  Run by background with its registers; when the
; code would not fit run_code (RC_SIZE), gen_ok stays clear and background interprets the runs.  The templates
; (gt_*: never run) give the opcodes.
; ----------------------------------------------------------------------------------------------------------------------
RC_SIZE = 32768
RC_LINE = 4200				; (the most a line can emit: 32 runs and the advance)
gen_runs:
	movem.l	d0-d7/a0-a6,-(sp)
	sf	gen_ok
	lea	run_code,a0
	lea	runs,a1
	moveq	#0,d7			; Y
	moveq	#0,d6			; the lines to advance (since the last line emitted)
	clr.w	gk_xc			; (the Blitter's values unknown: 0 is never a run's)
	clr.w	gk_dyi
	clr.w	gk_e1
	clr.w	gk_e3
	clr.l	gk_sync
.line:	move.w	(a1),d4			; the runs
	beq	.next
	cmp.l	#run_code+RC_SIZE-RC_LINE,a0
	bhs	.full
	tst.w	d6			; the advance: lea n * LB(a3),a3 (in steps of 204 lines), n x add.l d3,a4, the wrap
	beq.s	.adv0
	move.w	d6,d0
.lea:	move.w	d0,d1
	cmp.w	#204,d1
	bls.s	.lea1
	move.w	#204,d1
.lea1:	sub.w	d1,d0
	mulu	#LB,d1
	move.w	gt_lea,(a0)+
	move.w	d1,(a0)+
	tst.w	d0
	bne.s	.lea
	move.w	gt_add,d0
	move.w	d6,d1
	subq.w	#1,d1
.add:	move.w	d0,(a0)+
	dbf	d1,.add
	move.l	gt_wrap,(a0)+
	move.w	gt_wrap+4,(a0)+
	moveq	#0,d6
.adv0:	lea	4(a1),a2		; the runs
	subq.w	#1,d4
.run:	move.w	gt_dst,(a0)+		; lea dst(a3),a0; move.l a0,DST
	move.w	(a2),(a0)+
	move.l	gt_dst+4,(a0)+
	move.w	gt_src,(a0)+		; move.l tidx(a6),d0; lea srcgrp(a4),a0; swap; adda.w d0,a0; swap; move.l a0,SRC
	move.w	12(a2),(a0)+
	move.w	gt_src+4,(a0)+
	move.w	2(a2),(a0)+
	move.l	gt_src+8,(a0)+
	move.l	gt_src+12,(a0)+
	move.w	gt_src+16,(a0)+
	move.w	10(a2),d0		; DYI
	cmp.w	gk_dyi,d0
	beq.s	.dyi
	move.w	d0,gk_dyi
	move.w	gt_dyi,(a0)+
	move.w	d0,(a0)+
	move.w	gt_dyi+4,(a0)+
.dyi:	move.w	12(a2),d1		; SYI and the skew byte: by the table index and DYI
	swap	d1
	move.w	d0,d1
	cmp.l	gk_sync,d1
	beq.s	.sync
	move.l	d1,gk_sync
	move.w	gt_syi,(a0)+		; add.w #DYI,d0; move.w d0,SYI
	move.w	d0,(a0)+
	move.w	gt_syi+4,(a0)+
	move.w	gt_syi+6,(a0)+
	move.w	gt_ctl,(a0)+		; move.b tidx / 4(a5),SKEW
	move.w	12(a2),d1
	lsr.w	#2,d1
	move.w	d1,(a0)+
	move.w	gt_ctl+4,(a0)+
.sync:	move.w	4(a2),d0		; END1
	cmp.w	gk_e1,d0
	beq.s	.e1
	move.w	d0,gk_e1
	move.w	gt_e1,(a0)+
	move.w	d0,(a0)+
	move.w	gt_e1+4,(a0)+
.e1:	move.w	6(a2),d0		; END3
	cmp.w	gk_e3,d0
	beq.s	.e3
	move.w	d0,gk_e3
	move.w	gt_e3,(a0)+
	move.w	d0,(a0)+
	move.w	gt_e3+4,(a0)+
.e3:	moveq	#4,d1			; the Y count of a pass: 4 >> passes - 1 (four passes: 1)
	move.w	14(a2),d3
	lsr.w	d3,d1
	cmp.w	#3,d3
	bne.s	.yc
	moveq	#1,d1
.yc:	move.w	8(a2),d0		; the X count (with the Y count: one long when it changed)
	cmp.w	gk_xc,d0
	beq.s	.xc
	move.w	d0,gk_xc
	move.w	gt_xcyc,(a0)+
	move.w	d0,(a0)+
	move.w	d1,(a0)+
	move.w	gt_xcyc+6,(a0)+
	bra.s	.go
.xc:	move.w	gt_yc,(a0)+
	move.w	d1,(a0)+
	move.w	gt_yc+4,(a0)+
.go:	move.l	gt_go,(a0)+
	subq.w	#1,d3			; the further passes (the addresses run on)
	bmi.s	.nr
.pass:	move.w	gt_yc,(a0)+
	move.w	d1,(a0)+
	move.w	gt_yc+4,(a0)+
	move.l	gt_go,(a0)+
	dbf	d3,.pass
.nr:	lea	RUN_SZ(a2),a2
	dbf	d4,.run
	tst.w	2(a1)			; (overflow: F's opaque pixels again, as the loop does; the Blitter's values unknown)
	beq.s	.next
	lea	gt_fix,a3
	move.w	#(gt_fix_end-gt_fix)/2-1,d0
.cf:	move.w	(a3)+,(a0)+
	dbf	d0,.cf
	move.w	d7,-(gt_fix_end-gt_fix)+6(a0)
	clr.w	gk_xc
	clr.w	gk_dyi
	clr.w	gk_e1
	clr.w	gk_e3
	clr.l	gk_sync
.next:	addq.w	#1,d6
	lea	RUNLINE(a1),a1
	addq.w	#1,d7
	cmp.w	#256,d7
	blo	.line
	move.w	#$4E75,(a0)+		; rts
	st	gen_ok
.full:	movem.l	(sp)+,d0-d7/a0-a6
	rts

; the templates of gen_runs (never run; the immediates are placeholders)
gt_dst:	lea	$7FF0(a3),a0
	move.l	a0,$32(a2)
gt_src:	move.l	$7FF0(a6),d0
	lea	$7FF0(a4),a0
	swap	d0
	adda.w	d0,a0
	swap	d0
	move.l	a0,$24(a2)
gt_syi:	add.w	#$7FF0,d0
	move.w	d0,$22(a2)
gt_dyi:	move.w	#$7FF0,$30(a2)
gt_e1:	move.w	#$7FF0,$28(a2)
gt_e3:	move.w	#$7FF0,$2c(a2)
gt_ctl:	move.b	$7FF0(a5),$3d(a2)
gt_xcyc:	move.l	#$7FF07FF0,$36(a2)
gt_yc:	move.w	#$7FF0,$38(a2)
gt_go:	move.b	d2,$3c(a2)
gt_lea:	lea	$7FF0(a3),a3
gt_add:	add.l	d3,a4
gt_wrap:	cmp.l	a4,d5
	bhi.s	.w
	sub.l	d4,a4
.w:
gt_fix:	movem.l	d0-d7/a0-a6,-(sp)
	move.w	#$7FF0,d5
	moveq	#0,d3
	moveq	#13,d4
	jsr	opaque_words
	movem.l	(sp)+,d0-d7/a0-a6
	move.w	#$0203,$3a(a2)
	move.w	#8,$20(a2)
	move.w	#8,$2e(a2)
	move.w	#$FFFF,$2a(a2)
gt_fix_end:
	ifne	gt_src-gt_dst-8
	fail	"gen_runs: gt_dst changed size (an assembler optimization?)"
	endc
	ifne	gt_syi-gt_src-18
	fail	"gen_runs: gt_src changed size (an assembler optimization?)"
	endc
	ifne	gt_dyi-gt_syi-8
	fail	"gen_runs: gt_syi changed size (an assembler optimization?)"
	endc
	ifne	gt_e1-gt_dyi-6
	fail	"gen_runs: gt_dyi changed size (an assembler optimization?)"
	endc
	ifne	gt_e3-gt_e1-6
	fail	"gen_runs: gt_e1 changed size (an assembler optimization?)"
	endc
	ifne	gt_ctl-gt_e3-6
	fail	"gen_runs: gt_e3 changed size (an assembler optimization?)"
	endc
	ifne	gt_xcyc-gt_ctl-6
	fail	"gen_runs: gt_ctl changed size (an assembler optimization?)"
	endc
	ifne	gt_yc-gt_xcyc-8
	fail	"gen_runs: gt_xcyc changed size (an assembler optimization?)"
	endc
	ifne	gt_go-gt_yc-6
	fail	"gen_runs: gt_yc changed size (an assembler optimization?)"
	endc
	ifne	gt_lea-gt_go-4
	fail	"gen_runs: gt_go changed size (an assembler optimization?)"
	endc
	ifne	gt_add-gt_lea-4
	fail	"gen_runs: gt_lea changed size (an assembler optimization?)"
	endc
	ifne	gt_wrap-gt_add-2
	fail	"gen_runs: gt_add changed size (an assembler optimization?)"
	endc
	ifne	gt_fix-gt_wrap-6
	fail	"gen_runs: gt_wrap changed size (an assembler optimization?)"
	endc

; opaque_words: d5.w = picture line Y (0-255), d3 / d4 = the first and last omask word (0-13): F's opaque pixels of
; those words copied into the buffer being drawn (one masked pass a word, the four planes).  d0-d4 a0-a2 used.
opaque_words:
	move.w	d5,d0
	mulu	#28,d0
	lea	omask,a0
	add.w	d0,a0
	add.w	d3,a0
	add.w	d3,a0
	move.w	d5,d0
	add.w	#GUARD,d0
	mulu	#LB,d0
	move.w	d3,d1
	addq.w	#LEFT/16,d1
	lsl.w	#3,d1
	add.w	d1,d0
	move.l	buf_base+NBUF*4,a1
	add.l	d0,a1
	move.l	draw_base,a2
	add.l	d0,a2
	move.w	#2,B_SXI.w
	move.w	#2,B_DXI.w
	move.w	#2,B_SYI.w
	move.w	#2,B_DYI.w
	move.w	#1,B_XC.w
	clr.b	B_SKEW.w
	move.w	#$0203,B_HOP.w
	sub.w	d3,d4
.w:	move.w	(a0)+,d0
	beq.s	.n
	move.w	d0,B_END1.w
	move.l	a1,B_SRC.w
	move.l	a2,B_DST.w
	move.w	#4,B_YC.w
	move.b	#$C0,B_CTRL.w
.n:	addq.l	#8,a1
	addq.l	#8,a2
	dbf	d4,.w
	rts

; ----------------------------------------------------------------------------------------------------------------------
; copy_cells: the cells listed for the buffer being drawn, from F (movep.l: a byte of each plane, 8 rows)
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
	subq.w	#1,d6
.c:	move.w	(a6)+,d2
	clr.b	(a5,d2.w)
	bsr	cell_offset		; d0.l (or -1: not shown)
	bmi.s	.nx
	lea	(a2,d0.l),a0
	lea	(a3,d0.l),a1
	rept	8
	movep.l	(REPTN*LB)(a0),d1
	movep.l	d1,(REPTN*LB)(a1)
	endr
.nx:	dbf	d6,.c
.out:	rts

; cell_offset: d2.w = a cell -> d0.l = its first byte in a buffer (N flag: not shown).  d1 used.
cell_offset:
	move.w	d2,d1
	lsr.w	#5,d1			; r
	cmp.w	#2,d1
	blo.s	.no
	cmp.w	#29,d1
	bhi.s	.no
	move.w	#232+LEFT,d0
	lsl.w	#3,d1
	sub.w	d1,d0			; screen x
	moveq	#8,d1
	and.w	d0,d1
	lsr.w	#3,d1			; (the odd byte)
	lsr.w	#4,d0
	lsl.w	#3,d0
	add.w	d1,d0
	moveq	#31,d1
	and.w	d2,d1			; c: line 8 c
	lsl.w	#3,d1
	mulu	#LB,d1
	add.l	#PIC0,d1
	and.l	#$FFFF,d0
	add.l	d1,d0
	rts
.no:	moveq	#-1,d0
	rts

; ----------------------------------------------------------------------------------------------------------------------
; restore_damage: the buffer's last sprite rectangles from F (HOG passes of at most 32 words; the addresses run on)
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
; draw_sprites: the 32 entries ($A000-$A07F), offset $7C first (offset 0 on top); each as MAME draws it: at (X, Y),
; and again 256 pixels across and 256 lines up (its wrap), a copy drawn when it reaches the picture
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
	move.w	#$FFFF,B_END2.w
	move.w	#$7C,spr_offs
.ent:	move.w	spr_offs,d0
	lea	Z_RAM+$A000,a0
	add.w	d0,a0
	moveq	#0,d1
	move.b	(a0),d1
	lea	zx_sy,a1
	move.b	(a1,d1.w),d1		; sy
	move.w	#208,d3
	sub.w	d1,d3			; X = 208 - sy
	moveq	#0,d5
	move.b	3(a0),d5
	lea	zx_sx,a1
	move.b	(a1,d5.w),d5		; Y = sx
	moveq	#0,d6
	move.b	1(a0),d6		; the code byte (code, flip x 6, flip y 7)
	moveq	#$1F,d1
	and.b	2(a0),d1		; the colour
	lsl.w	#6,d6
	add.w	d1,d1
	or.w	d1,d6			; key = code byte << 6 | colour << 1 (| half)
	move.w	d6,ent_key
	move.w	d3,ent_x
	move.w	d5,ent_y
	bsr	draw_sprite		; (X, Y)
	move.w	ent_x,d3		; the wrap copies: X + 256 (sy - 256), Y - 256 (sx - 256)
	add.w	#256,d3
	cmp.w	#224,d3
	bge.s	.nx1
	move.w	ent_y,d5
	move.w	ent_key,d6
	bsr	draw_sprite
.nx1:	move.w	ent_y,d5
	sub.w	#256,d5
	cmp.w	#-32,d5
	ble.s	.nx2
	move.w	ent_x,d3
	move.w	ent_key,d6
	bsr	draw_sprite
	move.w	ent_x,d3
	add.w	#256,d3
	cmp.w	#224,d3
	bge.s	.nx2
	move.w	ent_y,d5
	sub.w	#256,d5
	move.w	ent_key,d6
	bsr	draw_sprite
.nx2:	subq.w	#4,spr_offs
	bpl	.ent
	move.w	draw_idx,d0
	add.w	d0,d0
	lea	dmg_n,a0
	move.w	spr_n,(a0,d0.w)
	rts

; draw_sprite: d3 = picture X (-47 .. 223), d5 = picture Y (-31 .. 255), d6 = the key (half 0): both halves, culled
; at the picture's sides
draw_sprite:
	cmp.w	#-32,d3
	ble.s	.out
	cmp.w	#224,d3
	bge.s	.out
	movem.w	d3/d5-d6,-(sp)
	cmp.w	#-16,d3			; the left half
	ble.s	.r
	bsr	draw_half
.r:	movem.w	(sp)+,d3/d5-d6
	add.w	#16,d3			; the right half
	cmp.w	#224,d3
	bge.s	.out
	addq.w	#1,d6
	bra	draw_half
.out:	rts

; held_regs: the generated code's registers (engine/sprite_programs.py): a1 END1, a6 END3, a3 DYI, a5 Y count,
; a4 the destination's low word, a2 control, d1 = 4, d2 = $C0, d4 = 160
held_regs	macro
	lea	B_END1.w,a1
	lea	B_END3.w,a6
	lea	B_DYI.w,a3
	lea	B_YC.w,a5
	lea	B_DST+2.w,a4
	lea	B_CTRL.w,a2
	moveq	#4,d1
	moveq	#-$40,d2
	move.w	#LB,d4
	endm

; draw_half: d3 = picture X of the half (-15 .. 223), d5 = picture Y (-31 .. 255), d6 = the key (code byte << 6 |
; colour << 1 | half).  The generated path (zx_shapes) when the shape has one and the destination does not cross 64 KB,
; else the row path (draw_cell); its damage listed, then F's opaque pixels over it (over_sprite).
draw_half:
	move.w	d3,cell_x
	move.w	d5,cell_y
	move.w	d6,cell_key
	cmp.w	#DMG_MAX,spr_n
	bhs	.out
	move.w	d6,d2
	bsr	sprite_baked		; a0 = the slot
	move.l	a0,cell_slot
	move.l	(a0),d6			; its shape's record (0: no generated code)
	beq	.slow
	if REN_GEN=0
	bra	.slow
	endc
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
	asr.w	#4,d3
	lsl.w	#3,d3			; the first word's byte in the line
	move.w	d5,d0
	add.w	#GUARD,d0
	add.w	d0,d0
	add.w	d0,d0
	lea	line_off,a0
	move.l	(a0,d0.w),d0
	ext.l	d3
	add.l	d3,d0			; the offset in the buffer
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
	move.l	(a0)+,d7
	move.l	(a0),a0
	movem.l	d1-d6/a1-a6,-(sp)
	held_regs
	move.w	d3,d0			; (the destination's low word)
	pea	.back(pc)
	move.l	d7,-(sp)
	rts				; (into the code; it returns to .back)
.back:	movem.l	(sp)+,d1-d6/a1-a6
	bra	over_sprite
.slow:	bsr	draw_cell
	bra	over_sprite
.out:	rts

; over_sprite: the half just drawn (its damage entry, the last one) under the characters: per picture line of it
; (0-255) and each of its words (omask's words 0-13), F's opaque pixels copied over (a masked one-word pass of the four
; planes where the word has any); lines in 8-line bands without opaque pixels in those words skipped (band_groups)
over_sprite:
	move.l	dmg_ptr,a0
	move.l	-8(a0),d0		; the offset
	move.w	-4(a0),d1		; the words (4 or 8)
	move.w	-2(a0),d2		; the lines
	divu	#LB,d0			; line (with the guard), byte in the line
	move.l	d0,d3
	swap	d3			; the byte
	sub.w	#GUARD,d0		; picture Y of the first line
	lsr.w	#3,d3			; the screen group
	subq.w	#LEFT/16,d3		; omask word (-3 .. 16)
	move.w	d3,d4
	cmp.w	#8,d1
	bne.s	.w1
	addq.w	#1,d4			; (two words)
.w1:	tst.w	d3
	bpl.s	.w2
	moveq	#0,d3
.w2:	cmp.w	#13,d4
	ble.s	.w3
	moveq	#13,d4
.w3:	sub.w	d3,d4			; words - 1
	bmi	.out
	moveq	#13,d1			; the words' bits in band_groups (bit 13 - g)
	sub.w	d3,d1
	moveq	#0,d6
	bset	d1,d6
	tst.w	d4
	beq.s	.g1
	subq.w	#1,d1
	bset	d1,d6
.g1:	move.w	d0,d5			; Y
	add.w	d0,d2			; the end line
	cmp.w	#256,d2
	ble.s	.e
	move.w	#256,d2
.e:	tst.w	d5
	bpl.s	.e1
	moveq	#0,d5
.e1:	cmp.w	d2,d5
	bge	.out
	; the pointers at line Y, word d3: omask, F, the buffer
	move.w	d5,d0
	mulu	#28,d0
	lea	omask,a0
	add.w	d0,a0
	add.w	d3,a0
	add.w	d3,a0
	move.w	d5,d0
	add.w	#GUARD,d0
	mulu	#LB,d0
	move.w	d3,d1
	addq.w	#LEFT/16,d1
	lsl.w	#3,d1
	add.w	d1,d0
	move.l	buf_base+NBUF*4,a1
	add.l	d0,a1
	move.l	draw_base,a3
	add.l	d0,a3
	lea	B_HT.w,a2
	move.w	#2,$20(a2)		; SXI, DXI, SYI, DYI 2; one word, no skew
	move.w	#2,$2e(a2)
	move.w	#2,$22(a2)
	move.w	#2,$30(a2)
	move.w	#1,$36(a2)
	clr.b	$3d(a2)
	move.w	#$0203,$3a(a2)
	lea	band_groups,a6
	moveq	#-1,d7			; (the band looked at last)
.ln:	move.w	d5,d0
	lsr.w	#3,d0
	cmp.w	d0,d7
	beq.s	.inb
	move.w	d0,d7
	add.w	d0,d0
	move.w	(a6,d0.w),d0
	and.w	d6,d0
	bne.s	.inb
	moveq	#7,d0			; (none: to the band's end)
	and.w	d5,d0
	subq.w	#8,d0
	neg.w	d0			; the lines left in the band
	add.w	d0,d5
	move.w	d0,d1
	mulu	#28,d1
	add.w	d1,a0
	mulu	#LB,d0
	add.l	d0,a1
	add.l	d0,a3
	bra.s	.nx
.inb:	move.w	(a0),d0
	beq.s	.w2b
	move.w	d0,$28(a2)		; END1: the opaque pixels
	move.l	a1,$24(a2)
	move.l	a3,$32(a2)
	move.w	#4,$38(a2)
	move.b	#$C0,$3c(a2)
.w2b:	tst.w	d4
	beq.s	.nl
	move.w	2(a0),d0
	beq.s	.nl
	move.w	d0,$28(a2)
	lea	8(a1),a4
	move.l	a4,$24(a2)
	lea	8(a3),a4
	move.l	a4,$32(a2)
	move.w	#4,$38(a2)
	move.b	#$C0,$3c(a2)
.nl:	lea	28(a0),a0
	lea	LB(a1),a1
	lea	LB(a3),a3
	addq.w	#1,d5
.nx:	cmp.w	d2,d5
	blt	.ln
	move.w	#-1,last_mode		; (the Blitter's registers changed)
	move.w	#$0203,B_HOP.w
	move.w	#$FFFF,B_END2.w
.out:	rts

; draw_cell: the row path for the half in cell_x / cell_y / cell_slot: clips at the side edges (one word), lists the
; damage.  A row is one HOG pass (Y count 4: the planes; X count 2 with NFSR when shifted, 1 when not).
draw_cell:
	move.l	cell_slot,a0
	addq.l	#8,a0			; (its header: the shape record, the aligned plane words' address)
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
	add.w	#GUARD,d1
	add.w	d1,d1
	add.w	d1,d1
	lea	line_off,a1
	move.l	(a1,d1.w),d1
	lsr.w	#1,d0
	add.w	d0,d1
	; the damage: the offset, the words a line, 32 lines
	addq.w	#1,spr_n
	move.l	dmg_ptr,a1
	move.l	d1,(a1)+
	move.w	d4,(a1)+
	move.w	#32,(a1)+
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

; sprite_baked: d2 = the key -> a0 = the slot (baked now on a miss).  Keeps d3-d7.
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
	movem.l	d0/d2-d7,-(sp)		; (full: all again from now on; what is drawn stays)
	bsr	cache_flush
	movem.l	(sp)+,d0/d2-d7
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

; bake_sprite: d2 = the key (code byte << 6 | colour << 1 | half), a0 = the slot.  The half's 32 rows from zx_spr (the
; turned sprite's three pixel bits a row, 32 pixels; the second copy bit-reversed: MAME's flip y; flip x: the rows
; from the last), its 7 pens' STE colours (zx_spen + colour * 8): bake_rows (mask, 4 planes) a row; then the slot:
; the shape's record (zx_shapes), the aligned words' address, n, (row * 160, mask << 16) for the opaque rows in
; zx_order's order, their 4 plane words, the same aligned.
bake_sprite:
	move.w	d2,d0
	lsr.w	#6,d0			; the code byte
	moveq	#$3F,d1
	and.w	d0,d1			; the code
	mulu	#768,d1
	lea	zx_spr,a1
	add.l	d1,a1
	btst	#7,d0
	beq.s	.nfy
	lea	384(a1),a1		; (flip y: the bit-reversed copy)
.nfy:	move.w	d2,d1
	and.w	#$3E,d1			; colour * 2
	lsl.w	#2,d1			; colour * 8
	lea	zx_spen,a2
	add.w	d1,a2			; its 8 pens' indices
	lea	bake_rows,a3		; 32 x (mask, 4 planes)
	moveq	#0,d7			; the row
.row:	move.w	d7,d1
	btst	#6,d0
	beq.s	.nfx
	eor.w	#31,d1			; (flip x: the rows from the last)
.nfx:	mulu	#12,d1
	lea	(a1,d1.w),a4
	movem.l	(a4),d3-d5		; the pixels' bits 0, 1, 2 (32 pixels)
	btst	#0,d2
	bne.s	.h1
	swap	d3			; (half 0: the high words)
	swap	d4
	swap	d5
.h1:	move.w	d3,d1
	or.w	d4,d1
	or.w	d5,d1
	move.w	d1,(a3)+		; the opaque mask
	movem.l	d0/d2/d7,-(sp)
	; plane k = the OR of the pixel masks (pixels 1-7) whose index has bit k
	moveq	#0,d6			; the plane
.pl:	moveq	#0,d1			; the plane's word
	moveq	#1,d7			; the pixel value
.px:	btst	d6,(a2,d7.w)
	beq.s	.nxp
	moveq	#-1,d2			; its mask: the bits as the value has them
	move.w	d3,d0
	btst	#0,d7
	bne.s	.b0
	not.w	d0
.b0:	and.w	d0,d2
	move.w	d4,d0
	btst	#1,d7
	bne.s	.b1
	not.w	d0
.b1:	and.w	d0,d2
	move.w	d5,d0
	btst	#2,d7
	bne.s	.b2
	not.w	d0
.b2:	and.w	d0,d2
	or.w	d2,d1
.nxp:	addq.w	#1,d7
	cmp.w	#8,d7
	bne.s	.px
	move.w	d1,(a3)+
	addq.w	#1,d6
	cmp.w	#4,d6
	bne.s	.pl
	movem.l	(sp)+,d0/d2/d7
	addq.w	#1,d7
	cmp.w	#32,d7
	bne	.row
	; the slot: the shape's record, the aligned words' address, n, the rows in zx_order's order, their planes
	move.w	d0,d1			; shape = code << 3 | flip x << 2 | flip y << 1 | half
	and.w	#$3F,d1
	lsl.w	#3,d1
	btst	#6,d0
	beq.s	.s1
	or.w	#4,d1
.s1:	btst	#7,d0
	beq.s	.s2
	or.w	#2,d1
.s2:	btst	#0,d2
	beq.s	.s3
	or.w	#1,d1
.s3:	move.w	d1,d0
	add.w	d1,d1
	add.w	d1,d1
	lea	zx_shapes,a4
	move.l	(a4,d1.w),(a0)+
	move.l	a0,a5			; (the plane words' address: below)
	addq.l	#4,a0
	lsl.w	#5,d0			; (zx_order: 32 bytes a shape)
	lea	zx_order,a4
	add.w	d0,a4
	moveq	#0,d0			; n
.cnt:	cmp.w	#32,d0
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
	include	"zx_assets.s"
zx_chars:	incbin	"zx_chars.bin"
zx_spr:		incbin	"zx_spr.bin"
zx_order:	incbin	"zx_order.bin"
zx_sstream:	incbin	"zx_sstream.bin"
zx_bgctl:	incbin	"zx_bgctl.bin"
zx_bgadj:	incbin	"zx_bgadj.bin"
	even
zx_strip:	incbin	"zx_strip.bin"

	section bss,bss
	even
buf_base:	ds.l	NBUF+1
draw_base:	ds.l	1
dmg_ptr:	ds.l	1
cell_slot:	ds.l	1
cc_off:		ds.l	1
bg_slb:		ds.l	1
bg_wrap:	ds.l	1
pal_ptr:	ds.l	NBUF			; per buffer: its palette
shown_pal:	ds.w	16
black_pal:	ds.w	16
shown_idx:	ds.w	1
prev_idx:	ds.w	1
draw_idx:	ds.w	1
pic_shown:	ds.w	1
spr_n:		ds.w	1
spr_offs:	ds.w	1
ent_key:	ds.w	1
ent_x:		ds.w	1
ent_y:		ds.w	1
cell_x:		ds.w	1
cell_y:		ds.w	1
cell_mode:	ds.w	1
cell_key:	ds.w	1
cc_cell:	ds.w	1
cc_line:	ds.w	1
cc_obyte:	ds.w	1
bg_kx:		ds.w	1
bg_ky:		ds.w	1
last_mode:	ds.w	1
sc_used:	ds.w	1
dmg_n:		ds.w	NBUF
dl_n:		ds.w	NBUF
band_black:	ds.b	4
frame_ready:	ds.b	1
tiles_full:	ds.b	1
runs_dirty:	ds.b	1
gen_ok:		ds.b	1		; run_code holds the runs' code (gen_runs)
gen_pending:	ds.b	1		; the runs changed: their code to be made when they stay
fg_seen:	ds.b	1
	even
dmg_list:	ds.b	NBUF*DMG_MAX*8		; per buffer: (offset.l, words a line.w, lines.w) a sprite half
line_off:	ds.l	BL			; the offset of picture line Y - GUARD in a buffer
band_groups:	ds.w	32			; per 8-line band: the omask words with opaque pixels (bit 13 - word)
omask:		ds.w	256*14			; per picture line: the character layer's opacity (MSB: the leftmost)
line_dirty:	ds.b	256
vcopy:		ds.b	1024			; the video RAM as drawn into F
dl_flag:	ds.b	NBUF*1024
dl_list:	ds.w	NBUF*1024
bake_rows:	ds.w	32*5
runs:		ds.b	256*RUNLINE
gk_sync:	ds.l	1		; (gen_runs: the Blitter's values the code before left)
gk_xc:		ds.w	1
gk_dyi:		ds.w	1
gk_e1:		ds.w	1
gk_e3:		ds.w	1
run_code:	ds.b	RC_SIZE
sc_index:	ds.l	16384			; per key: its slot (0: not baked)
sc_data:	ds.b	SC_SLOTS*SC_SIZE
	cnop	0,256
buffers:	ds.b	(NBUF+1)*BUFSZ
