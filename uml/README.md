# BFSL UML Profile

`BFSLProfile.mdzip` is a MagicDraw 17.0.3 project containing the `BFSL` UML Profile. It lets a binary
format be modeled graphically with the same meaning as a `.bfsl` file (see `docs/language-design.md` §10).
The XMI adapter (`src/bfsl/frontends/uml`, #9) translates models that use this profile into the common IR.

## Using the profile

In a new MagicDraw project: **File → Use Module…** → select `BFSLProfile.mdzip` and its shared `BFSL`
package (the package is shared through **Modules → Share Packages**, so other projects can use it). Then apply the
stereotypes to classes, attributes, enumerations and constraints and fill in their tags in the
element's Specification window (Tags section).

## Modeling conventions

- **Field order** is the order of the attributes in the class.
- **Field type** is the attribute's UML type: one of the profile's primitive types
  (`u8`, `u16`, `u32`, `u64`, `i8`, `i16`, `i32`, `i64`, `bytes`) or a class/enumeration
  stereotyped with BFSL stereotypes.
- **Expressions** (lengths, conditions, expected values, …) are written as strings in BFSL syntax,
  for example `payload_length`, `$value > 0`, `hex("89 50 4E 47 0D 0A 1A 0A")`.
- **References are by name**, as in the text language. The only exception is `BFSLChecksum.covers`,
  which references the covered attributes directly.

## Stereotypes and their IR counterparts

| Stereotype | Applies to | Tags | IR |
|---|---|---|---|
| `BFSLFormat` | Class | `endian: Endian [0..1]` | `FormatDecl` |
| `BFSLStruct` | Class | `endian: Endian [0..1]` | `StructDecl` |
| `BFSLUnion` | Class | — (each attribute is one alternative: name + type) | `UnionDecl`, `UnionAlternative` |
| `BFSLBitfield` | Class | `storage: IntKind`, `bitOrder: BitOrder` | `BitfieldDecl` |
| `BFSLBitfieldMember` | Property | `width: Integer`, `expect [0..1]`, `where [0..1]` | `BitfieldMember` |
| `BFSLEnum` | Enumeration | `underlying: IntKind`, `open: Boolean = false` | `EnumDecl` |
| `BFSLEnumValue` | EnumerationLiteral | `value` | `EnumMember.value` |
| `BFSLField` | Property | see below | `Field` |
| `BFSLPadding` | Property | `size`, `condition [0..1]` (present only if true; text: `pad` inside an `if` block) | `Padding` (`size`, `condition`) |
| `BFSLChecksum` | Property | `algorithm: ChecksumAlgorithm`, `covers: Property [1..*]`, `endian [0..1]` | `Field.checksum` (`Checksum`) |
| `BFSLConst` | Property | `value` | `ConstDecl` |
| `BFSLValidation` | Constraint | body of the constraint's specification | `CompositeDecl.validations` |
| `BFSLAssertion` | Constraint | body of the constraint's specification | `CompositeDecl.assertions` |

`BFSLField` tags (all optional, strings unless noted):

| Tag | Meaning | IR |
|---|---|---|
| `length` | length of a `bytes` field: `bytes[length]` | `BytesType.length` |
| `count` | element count of an array field: `T[count]` | `ArrayType.count` |
| `size` | `size` clause | `Field.size` |
| `endian: Endian` | byte-order override | `Field.endian` |
| `expect` | expected value | `Field.expect` |
| `where` | value condition (`$value`) | `Field.where` |
| `condition` | field present only if true (text: `if` block) | `Field.condition` |
| `repeatKind: RepeatKind` + `repeatCondition` | `T[] while …` / `T[] until …` | `Field.repeat` (`Repeat`) |
| `switchOn`, `switchCases [0..*]`, `switchDefault` | union selection; each case is `<value> => <alternative>` | `Field.switch` (`Switch`, `SwitchCase`) |

Enumerations used as tag types: `Endian` (big, little), `IntKind` (u8 … i64), `BitOrder`
(msb_first, lsb_first), `RepeatKind` (while, until), `ChecksumAlgorithm` (crc32).

Constants (`BFSLConst`) are attributes of any plain class (for example one named `Constants`);
the adapter collects them as top-level constants. The attribute's UML type is the constant type.

## Decisions to confirm with the team

- Expressions are BFSL-syntax strings, so the adapter needs to parse them with the expression part
  of the textX grammar (#3).
- `BFSLEnumValue`, `BFSLBitfieldMember` and `BFSLConst` are additions to the stereotype table in
  `docs/language-design.md` §10, which has no place for enum values, bit widths or constants.
