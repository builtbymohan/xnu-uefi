/* OpenPick: one run of bytes from address 0; it addresses everything from where it is. */
ENTRY(_head)
SECTIONS
{
	. = 0;
	.text : { KEEP(*(.text.head)) *(.text .text.* .rodata .rodata.*) }
	/DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
