/* BIOS MBR bootstrap for the first TempleOS partition.
 * Installation replaces the 440-byte MBR code area only.
 */
.code16
.section .text
_start:
    xorw %ax, %ax
    cli
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    movw %ax, %es
    sti
    cld
    movw $0x7c00, %si
    movw $0x0600, %di
    movw $256, %cx
    rep movsw
    ljmp $0, $(0x0600 + relocated - _start)
relocated:
    movb %dl, (0x0600 + drive - _start)
    movl (0x0600 + 446 + 8), %eax
    movl %eax, (0x0600 + dap - _start + 8)
    movw $(0x0600 + dap - _start), %si
    movb $0x42, %ah
    int $0x13
    jc failed
    cmpw $0xaa55, 0x7dfe
    jne failed
    movb (0x0600 + drive - _start), %dl
    ljmp $0, $0x7c00
failed:
    movw $0x0e21, %ax
    xorw %bx, %bx
    int $0x10
    cli
1:  hlt
    jmp 1b
drive:
    .byte 0
.balign 4
dap:
    .byte 16, 0
    .word 1, 0x7c00, 0
    .quad 0
