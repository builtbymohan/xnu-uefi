// What a phone's bootloader left on, read from the device tree it gave: the screen it lit, the watchdog it started, the way to
// restart the phone without PSCI, a serial port somebody asked for. OpenDuet.c (board_read) calls it once, the MMU still off.
//
// In Swift because it is all reading of somebody else's data: every byte goes through Tree's subscript, which knows the end of
// the tree, and no pointer is made here. A tree cut short or damaged gives zeros, never a read past it. What the properties
// mean is Linux's: drivers/of, its simple-framebuffer binding, mtk_wdt, msm-poweroff, earlycon; MediaTek's record of the
// screen is the one its kernels read (mtkfb). Written from what those do, not from their code.
//
// Nothing is allocated, nothing traps, only what Core.swift has is used. Board.S is what the compiler made of it
// (tools/mk-duetboard.py), so building OpenDuet needs no Swift.

/// The places in what is given back, 64 bits each. OpenDuet.c has the same list.
struct Found {
  static var screen: Int { 0 }           // the framebuffer's address
  static var width: Int { 1 }            // in pixels; 0: the tree does not say
  static var height: Int { 2 }
  static var stride: Int { 3 }           // pixels a line
  static var screenSize: Int { 4 }       // bytes kept for it; 0: not said
  static var mediatekWatchdog: Int { 5 } // the registers of MediaTek's watchdog and reset unit (toprgu)
  static var psHold: Int { 6 }           // Qualcomm's register that keeps the power on
  static var serial8250: Int { 7 }       // a 16550's registers, 4 bytes apart, from earlycon=
  static var serialPL011: Int { 8 }
  static var count: Int { 9 }
}

/// A flattened device tree, and no byte outside it.
struct Tree {
  let start: UnsafePointer<UInt8>
  let size: Int

  subscript(at: Int) -> UInt8 {
    if at < 0 || at >= size { return 0 }
    return start[at]
  }

  /// Big endian, as a tree's numbers are.
  @inline(never) func word(_ at: Int) -> UInt32 {
    (UInt32(self[at]) &<< 24) | (UInt32(self[at &+ 1]) &<< 16) | (UInt32(self[at &+ 2]) &<< 8) | UInt32(self[at &+ 3])
  }

  func offset(_ at: Int) -> Int { Int(word(at)) }

  @inline(never) func number(_ at: Int, cells: Int) -> UInt64 {
    if cells == 1 { return UInt64(word(at)) }
    if cells < 2 { return 0 }
    // (three cells: a PCI address, its flags first)
    let low = at &+ (cells &- 2) &* 4
    return (UInt64(word(low)) &<< 32) | UInt64(word(low &+ 4))
  }

  /// Little endian: what MediaTek's bootloader copies from its memory.
  func little(_ at: Int, bytes: Int) -> UInt64 {
    var value: UInt64 = 0
    var i = bytes
    while i > 0 {
      i = i &- 1
      value = (value &<< 8) | UInt64(self[at &+ i])
    }
    return value
  }

  @inline(never) func begins(_ at: Int, _ text: StaticString) -> Bool {
    var i = 0
    while i < text.utf8CodeUnitCount {
      if self[at &+ i] != text.utf8Start[i] { return false }
      i = i &+ 1
    }
    return true
  }

  @inline(never) func same(_ at: Int, _ text: StaticString) -> Bool {
    begins(at, text) && self[at &+ text.utf8CodeUnitCount] == 0
  }

  @inline(never) func length(_ at: Int) -> Int {
    var n = 0
    while self[at &+ n] != 0 { n = n &+ 1 }
    return n
  }

  /// Whether one of the strings from AT to END (a compatible property) is TEXT.
  func lists(_ at: Int, _ end: Int, _ text: StaticString) -> Bool {
    var i = at
    while i < end {
      if same(i, text) { return true }
      i = i &+ length(i) &+ 1
    }
    return false
  }

  /// MediaTek's watchdog: "mediatek,toprgu" in its own kernels, "mediatek,mt8183-wdt" and the like in Linux.
  func listsMediatekWatchdog(_ at: Int, _ end: Int) -> Bool {
    var i = at
    while i < end {
      let n = length(i)
      if begins(i, "mediatek,") && (same(i &+ n &- 6, "toprgu") || same(i &+ n &- 4, "-wdt")) { return true }
      i = i &+ n &+ 1
    }
    return false
  }
}

/// What is known of the node being read and of those it is in: the caller's memory, a row for each depth.
struct Level {
  static var depth: Int { 16 }
  static var addressCells: Int { 0 }     // of the node's children
  static var sizeCells: Int { 1 }
  static var ranges: Int { 2 }           // where the property stands; 0: none, or empty: the same addresses as outside
  static var rangesLength: Int { 3 }
  static var register: Int { 4 }         // the first address of reg, as the node's parent counts
  static var registerSize: Int { 5 }
  static var kind: Int { 6 }
  static var off: Int { 7 }
  static var columns: Int { 8 }

  let memory: UnsafeMutablePointer<UInt64>

  func get(_ depth: Int, _ column: Int) -> Int { Int(truncatingIfNeeded: memory[depth &* Level.columns &+ column]) }
  func set(_ depth: Int, _ column: Int, _ value: Int) {
    memory[depth &* Level.columns &+ column] = UInt64(truncatingIfNeeded: value)
  }
}

struct Kind {
  static var screen: Int { 1 }
  static var mediatekWatchdog: Int { 2 }
  static var psHold: Int { 3 }
}

struct Board {
  let tree: Tree
  let level: Level
  let found: UnsafeMutablePointer<UInt64>

  /// ADDRESS as the children of the node at DEPTH count it, as the processor does: each bus's ranges applied on the way up.
  func translated(_ address: UInt64, _ depth: Int) -> UInt64 {
    var address = address
    var at = depth
    while at > 0 {
      let table = level.get(at, Level.ranges), end = table &+ level.get(at, Level.rangesLength)
      let child = level.get(at, Level.addressCells), size = level.get(at, Level.sizeCells)
      let parent = level.get(at &- 1, Level.addressCells)
      let row = (child &+ parent &+ size) &* 4
      var i = table
      while row > 0 && table > 0 && i &+ row <= end {
        let from = tree.number(i, cells: child), length = tree.number(i &+ (child &+ parent) &* 4, cells: size)
        if address >= from && address &- from < length {
          address = address &- from &+ tree.number(i &+ child &* 4, cells: parent)
          break
        }
        i = i &+ row
      }
      at = at &- 1
    }
    return address
  }

  /// VALUE into PLACE, the first one found.
  func take(_ place: Int, _ value: UInt64) {
    if found[place] == 0 { found[place] = value }
  }

  func nodeEnds(_ depth: Int) {
    let kind = level.get(depth, Level.kind)
    if kind == 0 || level.get(depth, Level.off) != 0 || level.get(depth, Level.registerSize) == 0 { return }
    let address = translated(UInt64(truncatingIfNeeded: level.get(depth, Level.register)), depth &- 1)
    if address == 0 { return }
    if kind == Kind.mediatekWatchdog { take(Found.mediatekWatchdog, address) }
    if kind == Kind.psHold { take(Found.psHold, address) }
    if kind == Kind.screen && found[Found.width] != 0 && found[Found.height] != 0 && found[Found.stride] != 0 {
      found[Found.screen] = address
      found[Found.screenSize] = UInt64(truncatingIfNeeded: level.get(depth, Level.registerSize))
    }
  }

  func hex(_ from: Int) -> UInt64 {
    var at = from
    var value: UInt64 = 0
    if tree[at] == 0x30 && (tree[at &+ 1] | 0x20) == 0x78 { at = at &+ 2 }
    while true {
      let c = tree[at], small = c | 0x20
      var digit: UInt8 = 0
      if c >= 0x30 && c <= 0x39 { digit = c &- 0x30 }
      else if small >= 0x61 && small <= 0x66 { digit = small &- 0x57 }
      else { return value }
      value = (value &<< 4) | UInt64(digit)
      at = at &+ 1
    }
  }

  /// earlycon=uart8250,mmio32,ADDRESS and earlycon=pl011,ADDRESS: a port is written to only when it was asked for.
  func arguments(_ at: Int, _ end: Int) {
    var i = at
    while i < end {
      if i == at || tree[i &- 1] == 0x20 {
        if tree.begins(i, "earlycon=uart8250,mmio32,") { take(Found.serial8250, hex(i &+ 25)) }
        if tree.begins(i, "earlycon=pl011,mmio32,") { take(Found.serialPL011, hex(i &+ 22)) }
        else if tree.begins(i, "earlycon=pl011,") { take(Found.serialPL011, hex(i &+ 15)) }
      }
      i = i &+ 1
    }
  }

  /// MediaTek's record of the screen its bootloader lit. The older form is a struct as it was in memory (address, whether a
  /// panel was found, its rate, the bytes kept, its name); the newer one a property for each.
  func mediatekScreen(_ name: Int, _ at: Int, _ length: Int) {
    if tree.same(name, "atag,videolfb") && length >= 20 {
      take(Found.screen, tree.little(at, bytes: 8))
      take(Found.screenSize, tree.little(at &+ 16, bytes: 4))
    } else if length == 4 {
      if tree.same(name, "atag,videolfb-fb_base_h") {
        found[Found.screen] = found[Found.screen] | (UInt64(tree.word(at)) &<< 32)
      } else if tree.same(name, "atag,videolfb-fb_base_l") {
        found[Found.screen] = found[Found.screen] | UInt64(tree.word(at))
      } else if tree.same(name, "atag,videolfb-vramSize") {
        take(Found.screenSize, UInt64(tree.word(at)))
      }
    }
  }

  func property(_ depth: Int, _ inChosen: Bool, _ name: Int, _ at: Int, _ length: Int) {
    let end = at &+ length
    if tree.same(name, "#address-cells") && length == 4 {
      level.set(depth, Level.addressCells, tree.offset(at) & 3)
    } else if tree.same(name, "#size-cells") && length == 4 {
      level.set(depth, Level.sizeCells, tree.offset(at) & 3)
    } else if tree.same(name, "ranges") {
      level.set(depth, Level.ranges, length == 0 ? 0 : at)
      level.set(depth, Level.rangesLength, length)
    } else if tree.same(name, "status") {
      if !tree.same(at, "okay") && !tree.same(at, "ok") { level.set(depth, Level.off, 1) }
    } else if tree.same(name, "reg") && depth > 0 {
      let cells = level.get(depth &- 1, Level.addressCells), size = level.get(depth &- 1, Level.sizeCells)
      if length >= (cells &+ size) &* 4 {
        level.set(depth, Level.register, Int(truncatingIfNeeded: tree.number(at, cells: cells)))
        level.set(depth, Level.registerSize, Int(truncatingIfNeeded: tree.number(at &+ cells &* 4, cells: size)))
      }
    } else if tree.same(name, "compatible") {
      if tree.lists(at, end, "qcom,pshold") { level.set(depth, Level.kind, Kind.psHold) }
      else if tree.listsMediatekWatchdog(at, end) { level.set(depth, Level.kind, Kind.mediatekWatchdog) }
    } else if inChosen && depth == 1 {
      if tree.same(name, "bootargs") { arguments(at, end) } else { mediatekScreen(name, at, length) }
    }
  }

  /// The node at AT (its first property) is a screen of Linux's simple-framebuffer, whole and of the one kind used here.
  func simpleScreen(_ from: Int, _ strings: Int) -> Bool {
    var at = from, kind = false, format = false
    var width = 0, height = 0, stride = 0
    while at < tree.size {
      let token = tree.offset(at)
      if token == 4 { at = at &+ 4; continue }
      if token != 3 { break }
      let length = tree.offset(at &+ 4), name = strings &+ tree.offset(at &+ 8), value = at &+ 12
      if length > tree.size &- value { break }
      if tree.same(name, "compatible") { kind = tree.lists(value, value &+ length, "simple-framebuffer") }
      if tree.same(name, "format") { format = tree.same(value, "a8r8g8b8") || tree.same(value, "x8r8g8b8") }
      if tree.same(name, "width") { width = tree.offset(value) }
      if tree.same(name, "height") { height = tree.offset(value) }
      if tree.same(name, "stride") { stride = tree.offset(value) }
      if tree.same(name, "status") && !tree.same(value, "okay") && !tree.same(value, "ok") { return false }
      at = value &+ ((length &+ 3) & (0 &- 4))
    }
    if !kind || !format || width == 0 || height == 0 || stride < width &* 4 || (stride & 3) != 0 { return false }
    if found[Found.width] != 0 { return false }
    found[Found.width] = UInt64(truncatingIfNeeded: width)
    found[Found.height] = UInt64(truncatingIfNeeded: height)
    found[Found.stride] = UInt64(truncatingIfNeeded: stride &>> 2)
    return true
  }

  func read() {
    let strings = tree.offset(12)
    var at = tree.offset(8), depth = 0 &- 1, inChosen = false
    while at < tree.size {
      let token = tree.offset(at)
      at = at &+ 4
      if token == 1 {                   // a node: its name
        depth = depth &+ 1
        if depth >= Level.depth { return }
        var column = 0
        while column < Level.columns { level.set(depth, column, 0); column = column &+ 1 }
        level.set(depth, Level.addressCells, 2)
        level.set(depth, Level.sizeCells, 1)
        if depth > 0 { level.set(depth, Level.off, level.get(depth &- 1, Level.off)) }
        if depth == 1 { inChosen = tree.same(at, "chosen") || tree.same(at, "chosen@0") }
        at = (at &+ tree.length(at) &+ 4) & (0 &- 4)
        if inChosen && depth == 2 && simpleScreen(at, strings) { level.set(depth, Level.kind, Kind.screen) }
      } else if token == 2 {            // its end
        if depth < 0 { return }
        nodeEnds(depth)
        depth = depth &- 1
      } else if token == 3 {            // a property: its length, its name, its value
        let length = tree.offset(at), name = strings &+ tree.offset(at &+ 4)
        at = at &+ 8
        if depth < 0 || length > tree.size &- at { return }
        property(depth, inChosen, name, at, length)
        at = at &+ ((length &+ 3) & (0 &- 4))
      } else if token != 4 {
        return
      }
    }
  }
}

/// TREE, SIZE bytes of it; FOUND: Found.count numbers; MEMORY: Level.depth rows of Level.columns numbers.
@_silgen_name("duet_board")
public func duetBoard(_ tree: UnsafePointer<UInt8>, _ size: Int, _ found: UnsafeMutablePointer<UInt64>,
                      _ memory: UnsafeMutablePointer<UInt64>) {
  var i = 0
  while i < Found.count {
    found[i] = 0
    i = i &+ 1
  }
  Board(tree: Tree(start: tree, size: size), level: Level(memory: memory), found: found).read()
}
