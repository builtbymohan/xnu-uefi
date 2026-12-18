// The little of Swift's standard library Board.swift uses, for a compiler that has none for a machine without an operating
// system (the one in Apple's command line tools). The names and what they do are the standard library's, so Board.swift is
// ordinary Swift: tools/mk-duetboard.py also compiles it against the real one, to test it. Arithmetic wraps and is written
// so (&+, &-, &<<): nothing here can trap, there is no one to catch it.

precedencegroup AssignmentPrecedence { assignment: true }
precedencegroup FunctionArrowPrecedence { associativity: right higherThan: AssignmentPrecedence }
precedencegroup TernaryPrecedence { associativity: right higherThan: FunctionArrowPrecedence }
precedencegroup DefaultPrecedence { higherThan: TernaryPrecedence }
precedencegroup LogicalDisjunctionPrecedence { associativity: left higherThan: TernaryPrecedence }
precedencegroup LogicalConjunctionPrecedence { associativity: left higherThan: LogicalDisjunctionPrecedence }
precedencegroup ComparisonPrecedence { higherThan: LogicalConjunctionPrecedence }
precedencegroup CastingPrecedence { higherThan: ComparisonPrecedence }
precedencegroup AdditionPrecedence { associativity: left higherThan: CastingPrecedence }
precedencegroup MultiplicationPrecedence { associativity: left higherThan: AdditionPrecedence }
precedencegroup BitwiseShiftPrecedence { higherThan: MultiplicationPrecedence }
infix operator || : LogicalDisjunctionPrecedence
infix operator && : LogicalConjunctionPrecedence
infix operator == : ComparisonPrecedence
infix operator != : ComparisonPrecedence
infix operator < : ComparisonPrecedence
infix operator <= : ComparisonPrecedence
infix operator > : ComparisonPrecedence
infix operator >= : ComparisonPrecedence
infix operator &+ : AdditionPrecedence
infix operator &- : AdditionPrecedence
infix operator | : AdditionPrecedence
infix operator & : MultiplicationPrecedence
infix operator &* : MultiplicationPrecedence
infix operator &<< : BitwiseShiftPrecedence
infix operator &>> : BitwiseShiftPrecedence
prefix operator !

@_marker protocol Copyable {}
@_marker protocol Escapable {}
@_marker protocol BitwiseCopyable {}
typealias Void = ()

// --- literals
protocol _ExpressibleByBuiltinIntegerLiteral {
  init(_builtinIntegerLiteral value: Builtin.IntLiteral)
}
protocol ExpressibleByIntegerLiteral {
  associatedtype IntegerLiteralType: _ExpressibleByBuiltinIntegerLiteral
  init(integerLiteral value: IntegerLiteralType)
}
protocol ExpressibleByFloatLiteral {}
protocol _ExpressibleByBuiltinBooleanLiteral {
  init(_builtinBooleanLiteral value: Builtin.Int1)
}
protocol ExpressibleByBooleanLiteral {
  associatedtype BooleanLiteralType: _ExpressibleByBuiltinBooleanLiteral
  init(booleanLiteral value: BooleanLiteralType)
}
protocol _ExpressibleByBuiltinUnicodeScalarLiteral {
  init(_builtinUnicodeScalarLiteral value: Builtin.Int32)
}
protocol ExpressibleByUnicodeScalarLiteral {
  associatedtype UnicodeScalarLiteralType: _ExpressibleByBuiltinUnicodeScalarLiteral
  init(unicodeScalarLiteral value: UnicodeScalarLiteralType)
}
protocol _ExpressibleByBuiltinExtendedGraphemeClusterLiteral: _ExpressibleByBuiltinUnicodeScalarLiteral {
  init(_builtinExtendedGraphemeClusterLiteral start: Builtin.RawPointer, utf8CodeUnitCount: Builtin.Word, isASCII: Builtin.Int1)
}
protocol ExpressibleByExtendedGraphemeClusterLiteral: ExpressibleByUnicodeScalarLiteral {
  associatedtype ExtendedGraphemeClusterLiteralType: _ExpressibleByBuiltinExtendedGraphemeClusterLiteral
  init(extendedGraphemeClusterLiteral value: ExtendedGraphemeClusterLiteralType)
}
protocol _ExpressibleByBuiltinStringLiteral: _ExpressibleByBuiltinExtendedGraphemeClusterLiteral {
  init(_builtinStringLiteral start: Builtin.RawPointer, utf8CodeUnitCount: Builtin.Word, isASCII: Builtin.Int1)
}
protocol ExpressibleByStringLiteral: ExpressibleByExtendedGraphemeClusterLiteral {
  associatedtype StringLiteralType: _ExpressibleByBuiltinStringLiteral
  init(stringLiteral value: StringLiteralType)
}
typealias IntegerLiteralType = Int
typealias BooleanLiteralType = Bool
typealias StringLiteralType = StaticString
typealias UnicodeScalarType = StaticString
typealias ExtendedGraphemeClusterType = StaticString

// --- the types
struct Bool: _ExpressibleByBuiltinBooleanLiteral, ExpressibleByBooleanLiteral {
  var _value: Builtin.Int1
  @_transparent init(_ value: Builtin.Int1) { _value = value }
  @_transparent init(_builtinBooleanLiteral value: Builtin.Int1) { _value = value }
  @_transparent init(booleanLiteral value: Bool) { self = value }
  @_transparent static prefix func ! (a: Bool) -> Bool { Bool(Builtin.xor_Int1(a._value, true._value)) }
  @_transparent static func && (a: Bool, b: @autoclosure () -> Bool) -> Bool { a ? b() : false }
  @_transparent static func || (a: Bool, b: @autoclosure () -> Bool) -> Bool { a ? true : b() }
}

public struct UInt8: _ExpressibleByBuiltinIntegerLiteral, ExpressibleByIntegerLiteral {
  var _value: Builtin.Int8
  @_transparent init(_ value: Builtin.Int8) { _value = value }
  @_transparent init(_builtinIntegerLiteral value: Builtin.IntLiteral) {
    _value = Builtin.s_to_u_checked_trunc_IntLiteral_Int8(value).0
  }
  @_transparent init(integerLiteral value: UInt8) { self = value }
  @_transparent init(truncatingIfNeeded value: UInt32) { _value = Builtin.truncOrBitCast_Int32_Int8(value._value) }
  @_transparent init(truncatingIfNeeded value: UInt64) { _value = Builtin.truncOrBitCast_Int64_Int8(value._value) }
  @_transparent init(truncatingIfNeeded value: Int) { _value = Builtin.truncOrBitCast_Int64_Int8(value._value) }
  @_transparent static func &+ (a: UInt8, b: UInt8) -> UInt8 { UInt8(Builtin.add_Int8(a._value, b._value)) }
  @_transparent static func &- (a: UInt8, b: UInt8) -> UInt8 { UInt8(Builtin.sub_Int8(a._value, b._value)) }
  @_transparent static func &* (a: UInt8, b: UInt8) -> UInt8 { UInt8(Builtin.mul_Int8(a._value, b._value)) }
  @_transparent static func & (a: UInt8, b: UInt8) -> UInt8 { UInt8(Builtin.and_Int8(a._value, b._value)) }
  @_transparent static func | (a: UInt8, b: UInt8) -> UInt8 { UInt8(Builtin.or_Int8(a._value, b._value)) }
  @_transparent static func == (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_eq_Int8(a._value, b._value)) }
  @_transparent static func != (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_ne_Int8(a._value, b._value)) }
  @_transparent static func < (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_ult_Int8(a._value, b._value)) }
  @_transparent static func <= (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_ule_Int8(a._value, b._value)) }
  @_transparent static func > (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_ugt_Int8(a._value, b._value)) }
  @_transparent static func >= (a: UInt8, b: UInt8) -> Bool { Bool(Builtin.cmp_uge_Int8(a._value, b._value)) }
  @_transparent static func &<< (a: UInt8, b: UInt8) -> UInt8 {
    UInt8(Builtin.shl_Int8(a._value, Builtin.and_Int8(b._value, (7 as UInt8)._value)))
  }
  @_transparent static func &>> (a: UInt8, b: UInt8) -> UInt8 {
    UInt8(Builtin.lshr_Int8(a._value, Builtin.and_Int8(b._value, (7 as UInt8)._value)))
  }
}

struct UInt32: _ExpressibleByBuiltinIntegerLiteral, ExpressibleByIntegerLiteral {
  var _value: Builtin.Int32
  @_transparent init(_ value: Builtin.Int32) { _value = value }
  @_transparent init(_builtinIntegerLiteral value: Builtin.IntLiteral) {
    _value = Builtin.s_to_u_checked_trunc_IntLiteral_Int32(value).0
  }
  @_transparent init(integerLiteral value: UInt32) { self = value }
  @_transparent init(_ value: UInt8) { _value = Builtin.zextOrBitCast_Int8_Int32(value._value) }
  @_transparent init(truncatingIfNeeded value: UInt64) { _value = Builtin.truncOrBitCast_Int64_Int32(value._value) }
  @_transparent init(truncatingIfNeeded value: Int) { _value = Builtin.truncOrBitCast_Int64_Int32(value._value) }
  @_transparent static func &+ (a: UInt32, b: UInt32) -> UInt32 { UInt32(Builtin.add_Int32(a._value, b._value)) }
  @_transparent static func &- (a: UInt32, b: UInt32) -> UInt32 { UInt32(Builtin.sub_Int32(a._value, b._value)) }
  @_transparent static func &* (a: UInt32, b: UInt32) -> UInt32 { UInt32(Builtin.mul_Int32(a._value, b._value)) }
  @_transparent static func & (a: UInt32, b: UInt32) -> UInt32 { UInt32(Builtin.and_Int32(a._value, b._value)) }
  @_transparent static func | (a: UInt32, b: UInt32) -> UInt32 { UInt32(Builtin.or_Int32(a._value, b._value)) }
  @_transparent static func == (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_eq_Int32(a._value, b._value)) }
  @_transparent static func != (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_ne_Int32(a._value, b._value)) }
  @_transparent static func < (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_ult_Int32(a._value, b._value)) }
  @_transparent static func <= (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_ule_Int32(a._value, b._value)) }
  @_transparent static func > (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_ugt_Int32(a._value, b._value)) }
  @_transparent static func >= (a: UInt32, b: UInt32) -> Bool { Bool(Builtin.cmp_uge_Int32(a._value, b._value)) }
  @_transparent static func &<< (a: UInt32, b: UInt32) -> UInt32 {
    UInt32(Builtin.shl_Int32(a._value, Builtin.and_Int32(b._value, (31 as UInt32)._value)))
  }
  @_transparent static func &>> (a: UInt32, b: UInt32) -> UInt32 {
    UInt32(Builtin.lshr_Int32(a._value, Builtin.and_Int32(b._value, (31 as UInt32)._value)))
  }
}

public struct UInt64: _ExpressibleByBuiltinIntegerLiteral, ExpressibleByIntegerLiteral {
  var _value: Builtin.Int64
  @_transparent init(_ value: Builtin.Int64) { _value = value }
  @_transparent init(_builtinIntegerLiteral value: Builtin.IntLiteral) {
    _value = Builtin.s_to_u_checked_trunc_IntLiteral_Int64(value).0
  }
  @_transparent init(integerLiteral value: UInt64) { self = value }
  @_transparent init(_ value: UInt8) { _value = Builtin.zextOrBitCast_Int8_Int64(value._value) }
  @_transparent init(_ value: UInt32) { _value = Builtin.zextOrBitCast_Int32_Int64(value._value) }
  @_transparent init(truncatingIfNeeded value: Int) { _value = value._value }
  @_transparent static func &+ (a: UInt64, b: UInt64) -> UInt64 { UInt64(Builtin.add_Int64(a._value, b._value)) }
  @_transparent static func &- (a: UInt64, b: UInt64) -> UInt64 { UInt64(Builtin.sub_Int64(a._value, b._value)) }
  @_transparent static func &* (a: UInt64, b: UInt64) -> UInt64 { UInt64(Builtin.mul_Int64(a._value, b._value)) }
  @_transparent static func & (a: UInt64, b: UInt64) -> UInt64 { UInt64(Builtin.and_Int64(a._value, b._value)) }
  @_transparent static func | (a: UInt64, b: UInt64) -> UInt64 { UInt64(Builtin.or_Int64(a._value, b._value)) }
  @_transparent static func == (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_eq_Int64(a._value, b._value)) }
  @_transparent static func != (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_ne_Int64(a._value, b._value)) }
  @_transparent static func < (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_ult_Int64(a._value, b._value)) }
  @_transparent static func <= (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_ule_Int64(a._value, b._value)) }
  @_transparent static func > (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_ugt_Int64(a._value, b._value)) }
  @_transparent static func >= (a: UInt64, b: UInt64) -> Bool { Bool(Builtin.cmp_uge_Int64(a._value, b._value)) }
  @_transparent static func &<< (a: UInt64, b: UInt64) -> UInt64 {
    UInt64(Builtin.shl_Int64(a._value, Builtin.and_Int64(b._value, (63 as UInt64)._value)))
  }
  @_transparent static func &>> (a: UInt64, b: UInt64) -> UInt64 {
    UInt64(Builtin.lshr_Int64(a._value, Builtin.and_Int64(b._value, (63 as UInt64)._value)))
  }
}

public struct Int: _ExpressibleByBuiltinIntegerLiteral, ExpressibleByIntegerLiteral {
  var _value: Builtin.Int64
  @_transparent init(_ value: Builtin.Int64) { _value = value }
  @_transparent init(_builtinIntegerLiteral value: Builtin.IntLiteral) {
    _value = Builtin.s_to_s_checked_trunc_IntLiteral_Int64(value).0
  }
  @_transparent init(integerLiteral value: Int) { self = value }
  @_transparent init(_ value: UInt8) { _value = Builtin.zextOrBitCast_Int8_Int64(value._value) }
  @_transparent init(_ value: UInt32) { _value = Builtin.zextOrBitCast_Int32_Int64(value._value) }
  @_transparent init(truncatingIfNeeded value: UInt64) { _value = value._value }
  @_transparent static func &+ (a: Int, b: Int) -> Int { Int(Builtin.add_Int64(a._value, b._value)) }
  @_transparent static func &- (a: Int, b: Int) -> Int { Int(Builtin.sub_Int64(a._value, b._value)) }
  @_transparent static func &* (a: Int, b: Int) -> Int { Int(Builtin.mul_Int64(a._value, b._value)) }
  @_transparent static func & (a: Int, b: Int) -> Int { Int(Builtin.and_Int64(a._value, b._value)) }
  @_transparent static func | (a: Int, b: Int) -> Int { Int(Builtin.or_Int64(a._value, b._value)) }
  @_transparent static func == (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_eq_Int64(a._value, b._value)) }
  @_transparent static func != (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_ne_Int64(a._value, b._value)) }
  @_transparent static func < (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_slt_Int64(a._value, b._value)) }
  @_transparent static func <= (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_sle_Int64(a._value, b._value)) }
  @_transparent static func > (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_sgt_Int64(a._value, b._value)) }
  @_transparent static func >= (a: Int, b: Int) -> Bool { Bool(Builtin.cmp_sge_Int64(a._value, b._value)) }
  @_transparent static func &<< (a: Int, b: Int) -> Int {
    Int(Builtin.shl_Int64(a._value, Builtin.and_Int64(b._value, (63 as Int)._value)))
  }
  @_transparent static func &>> (a: Int, b: Int) -> Int {
    Int(Builtin.ashr_Int64(a._value, Builtin.and_Int64(b._value, (63 as Int)._value)))
  }
}

public struct UnsafePointer<Pointee> {
  var _rawValue: Builtin.RawPointer
  @_transparent init(_ value: Builtin.RawPointer) { _rawValue = value }
  subscript(i: Int) -> Pointee {
    Builtin.load(Builtin.gep_Word(_rawValue, Builtin.truncOrBitCast_Int64_Word(i._value), Pointee.self))
  }
}

public struct UnsafeMutablePointer<Pointee> {
  var _rawValue: Builtin.RawPointer
  subscript(i: Int) -> Pointee {
    get { Builtin.load(Builtin.gep_Word(_rawValue, Builtin.truncOrBitCast_Int64_Word(i._value), Pointee.self)) }
    nonmutating set {
      Builtin.assign(newValue, Builtin.gep_Word(_rawValue, Builtin.truncOrBitCast_Int64_Word(i._value), Pointee.self))
    }
  }
}

struct StaticString: _ExpressibleByBuiltinStringLiteral, ExpressibleByStringLiteral {
  var _start: Builtin.RawPointer
  var _count: Builtin.Word
  @_transparent init(_builtinUnicodeScalarLiteral value: Builtin.Int32) {
    _start = Builtin.inttoptr_Word(Builtin.zextOrBitCast_Int32_Word(value))
    _count = Builtin.zextOrBitCast_Int32_Word(value)
  }
  @_transparent init(_builtinExtendedGraphemeClusterLiteral start: Builtin.RawPointer,
                            utf8CodeUnitCount: Builtin.Word, isASCII: Builtin.Int1) {
    _start = start
    _count = utf8CodeUnitCount
  }
  @_transparent init(_builtinStringLiteral start: Builtin.RawPointer, utf8CodeUnitCount: Builtin.Word,
                            isASCII: Builtin.Int1) {
    _start = start
    _count = utf8CodeUnitCount
  }
  @_transparent init(unicodeScalarLiteral value: StaticString) { self = value }
  @_transparent init(extendedGraphemeClusterLiteral value: StaticString) { self = value }
  @_transparent init(stringLiteral value: StaticString) { self = value }
  @_transparent var utf8Start: UnsafePointer<UInt8> { UnsafePointer(_start) }
  @_transparent var utf8CodeUnitCount: Int { Int(Builtin.sextOrBitCast_Word_Int64(_count)) }
}
