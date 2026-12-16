// stress/dds_fastdds_102.cpp -- messages made by eProsima's Fast DDS, for Strathe's DDS reader to read back (PROJECT_STATUS.md
// #102). Built and run by stress/dds_fastdds_102.py, which explains it; nothing in Strathe itself uses it.
//
//   runtime LIST SEED          types built at run time from a list of steps, encoded by Fast DDS's DynamicPubSubType
//   generated SEED ROUNDS      types fastddsgen turned into C++, encoded by that generated code, in both byte orders
//   send IN / receive IN N     a vehicle's topics over a real DDS network, from one process to another
//
// Values are drawn here and set one by one, so what a message should hold never comes from a decoder.
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <thread>

#include <sys/wait.h>
#include <unistd.h>

#include <fastcdr/Cdr.h>
#include <fastdds/dds/domain/DomainParticipant.hpp>
#include <fastdds/dds/domain/DomainParticipantFactory.hpp>
#include <fastdds/dds/publisher/DataWriter.hpp>
#include <fastdds/dds/publisher/Publisher.hpp>
#include <fastdds/dds/subscriber/DataReader.hpp>
#include <fastdds/dds/subscriber/SampleInfo.hpp>
#include <fastdds/dds/subscriber/Subscriber.hpp>
#include <fastdds/dds/topic/Topic.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicData.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicDataFactory.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicPubSubType.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicTypeBuilder.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicTypeBuilderFactory.hpp>
#include <fastdds/dds/xtypes/dynamic_types/DynamicTypeMember.hpp>
#include <fastdds/dds/xtypes/dynamic_types/MemberDescriptor.hpp>
#include <fastdds/dds/xtypes/dynamic_types/TypeDescriptor.hpp>
#include <fastdds/dds/xtypes/type_representation/ITypeObjectRegistry.hpp>
#include <fastdds/rtps/transport/UDPv4TransportDescriptor.hpp>

#include "dds_fastdds_102.hpp"

using namespace eprosima::fastdds::dds;
using eprosima::fastdds::rtps::SerializedPayload_t;
using TypeP = traits<DynamicType>::ref_type;
using DataP = traits<DynamicData>::ref_type;

static std::mt19937_64 rnd;
uint64_t pick(uint64_t n) { return rnd() % n; }

struct Bad : std::runtime_error { using std::runtime_error::runtime_error; };
static void ok(ReturnCode_t r, const char* what) { if (r != RETCODE_OK) throw Bad(std::string(what) + " refused, code " + std::to_string(r)); }

static std::string hex(const unsigned char* p, size_t n)
{
    static const char* d = "0123456789abcdef";
    std::string s;
    for (size_t i = 0; i < n; ++i) { s += d[p[i] >> 4]; s += d[p[i] & 15]; }
    return s;
}

std::string quote(const std::string& s, bool byte)
{
    std::string o = "\"";
    for (unsigned char c : s)
    {
        char b[8];
        if (c == '"' || c == '\\') { o += '\\'; o += char(c); }
        else if (c < 32 || (byte && c > 126)) { snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += char(c);
    }
    return o + "\"";
}

std::string num(double x)                // so that Python reads the same double back, as a float
{
    if (std::isnan(x)) return "NaN";
    if (std::isinf(x)) return x > 0 ? "Infinity" : "-Infinity";
    char b[40];
    snprintf(b, sizeof b, "%.17g", x);
    return std::string(b).find_first_of(".e") == std::string::npos ? std::string(b) + ".0" : b;
}

double real(bool single)
{
    std::normal_distribution<double> g;
    double v[] = {0.0, -0.0, 1.0, g(rnd), g(rnd) * std::pow(10.0, double(pick(61)) - 30), INFINITY, -INFINITY};
    double x = v[pick(7)];
    return single ? double(float(x)) : x;
}

template <class T> static T whole()
{
    T v[] = {std::numeric_limits<T>::min(), std::numeric_limits<T>::max(), 0, 1, T(rnd())};
    return v[pick(5)];
}

static TypeP plain(TypeP t)                     // past any typedefs
{
    while (t->get_kind() == TK_ALIAS)
    {
        traits<TypeDescriptor>::ref_type d {traits<TypeDescriptor>::make_shared()};
        ok(t->get_descriptor(d), "descriptor");
        t = d->base_type();
    }
    return t;
}

static std::vector<traits<MemberDescriptor>::ref_type> members(const TypeP& t)
{
    std::vector<traits<MemberDescriptor>::ref_type> out;
    for (uint32_t i = 0; i < t->get_member_count(); ++i)
    {
        traits<DynamicTypeMember>::ref_type m;
        ok(t->get_member_by_index(m, i), "member");
        traits<MemberDescriptor>::ref_type d {traits<MemberDescriptor>::make_shared()};
        ok(m->get_descriptor(d), "member descriptor");
        out.push_back(d);
    }
    return out;
}

static void set_int(DataP& d, MemberId id, TypeKind k, int64_t v)
{
    switch (k)
    {
        case TK_BOOLEAN: return ok(d->set_boolean_value(id, v != 0), "boolean");
        case TK_BYTE: return ok(d->set_byte_value(id, eprosima::fastdds::rtps::octet(v)), "byte");
        case TK_INT8: return ok(d->set_int8_value(id, int8_t(v)), "int8");
        case TK_UINT8: return ok(d->set_uint8_value(id, uint8_t(v)), "uint8");
        case TK_INT16: return ok(d->set_int16_value(id, int16_t(v)), "int16");
        case TK_UINT16: return ok(d->set_uint16_value(id, uint16_t(v)), "uint16");
        case TK_INT32: return ok(d->set_int32_value(id, int32_t(v)), "int32");
        case TK_UINT32: return ok(d->set_uint32_value(id, uint32_t(v)), "uint32");
        case TK_INT64: return ok(d->set_int64_value(id, v), "int64");
        case TK_UINT64: return ok(d->set_uint64_value(id, uint64_t(v)), "uint64");
        default: throw Bad("not an integer kind: " + std::to_string(int(k)));
    }
}

std::string text(bool bounded, uint32_t bound)
{
    static const char* parts[] = {"a", "b", "c", "X", "Y", "Z", " ", "0", "7", "_"};
    std::string s;
    for (uint64_t n = pick(bounded ? std::min<uint32_t>(bound, 9) + 1 : 10); n; --n) s += parts[pick(10)];
    return s;
}

static std::string inside(DataP& d, const TypeP& t, int depth);

/// Draws a value for one place in a message, sets it, and returns it as JSON.
static std::string fill(DataP& d, MemberId id, const TypeP& declared, int depth)
{
    TypeP t = plain(declared);
    switch (t->get_kind())
    {
        case TK_BOOLEAN: { bool v = pick(2); set_int(d, id, TK_BOOLEAN, v); return v ? "true" : "false"; }
        case TK_BYTE: case TK_UINT8: { auto v = whole<uint8_t>(); set_int(d, id, t->get_kind(), v); return std::to_string(v); }
        case TK_INT8: { auto v = whole<int8_t>(); set_int(d, id, TK_INT8, v); return std::to_string(v); }
        case TK_INT16: { auto v = whole<int16_t>(); set_int(d, id, TK_INT16, v); return std::to_string(v); }
        case TK_UINT16: { auto v = whole<uint16_t>(); set_int(d, id, TK_UINT16, v); return std::to_string(v); }
        case TK_INT32: { auto v = whole<int32_t>(); set_int(d, id, TK_INT32, v); return std::to_string(v); }
        case TK_UINT32: { auto v = whole<uint32_t>(); set_int(d, id, TK_UINT32, v); return std::to_string(v); }
        case TK_INT64: { auto v = whole<int64_t>(); set_int(d, id, TK_INT64, v); return std::to_string(v); }
        case TK_UINT64: { auto v = whole<uint64_t>(); set_int(d, id, TK_UINT64, int64_t(v)); return std::to_string(v); }
        case TK_FLOAT32: { double v = real(true); ok(d->set_float32_value(id, float(v)), "float"); return num(v); }
        case TK_FLOAT64: { double v = real(false); ok(d->set_float64_value(id, v), "double"); return num(v); }
        case TK_FLOAT128: { double v = real(false); ok(d->set_float128_value(id, v), "long double"); return num(v); }
        case TK_CHAR8: { char v = char(32 + pick(95)); ok(d->set_char8_value(id, v), "char"); return quote(std::string(1, v)); }
        case TK_CHAR16: { char v = char(32 + pick(95)); ok(d->set_char16_value(id, wchar_t(v)), "wchar"); return quote(std::string(1, v)); }
        case TK_STRING8: case TK_STRING16:
        {
            traits<TypeDescriptor>::ref_type x {traits<TypeDescriptor>::make_shared()};
            ok(t->get_descriptor(x), "string descriptor");
            uint32_t b = x->bound().empty() ? 0 : x->bound()[0];
            std::string s = text(b != 0, b);
            if (t->get_kind() == TK_STRING8)
            {
                if (!b && pick(3) == 0) s += "\xc3\xa9";
                ok(d->set_string_value(id, s), "string");
            }
            else ok(d->set_wstring_value(id, std::wstring(s.begin(), s.end())), "wstring");
            return quote(s);
        }
        case TK_ENUM:
        {
            auto m = members(t);
            auto& e = m[pick(m.size())];
            int64_t v = std::stoll(e->literal_value());
            set_int(d, id, plain(e->type())->get_kind(), v);
            return std::to_string(v);
        }
        case TK_BITMASK:
        {
            traits<TypeDescriptor>::ref_type x {traits<TypeDescriptor>::make_shared()};
            ok(t->get_descriptor(x), "bitmask descriptor");
            uint32_t bits = x->bound()[0];
            uint64_t v = 0;
            std::string o;
            for (auto& m : members(t))
            {
                uint64_t on = pick(2);
                v |= on << m->position();
                o += (o.empty() ? "" : ", ") + quote(m->name().to_string()) + ": " + std::to_string(on);
            }
            set_int(d, id, bits <= 8 ? TK_UINT8 : bits <= 16 ? TK_UINT16 : bits <= 32 ? TK_UINT32 : TK_UINT64, int64_t(v));
            return "{" + o + "}";
        }
        default:
        {
            DataP c = DynamicDataFactory::get_instance()->create_data(declared);          // a typedef stays one, or it's refused
            if (!c) throw Bad("create_data refused kind " + std::to_string(int(t->get_kind())));
            std::string o = inside(c, t, depth + 1);
            ok(d->set_complex_value(id, c), "a nested value");
            return o;
        }
    }
}

static std::string shape(const std::vector<std::string>& flat, const BoundSeq& dims, size_t k, size_t& at)
{
    std::string o = "[";
    for (uint32_t i = 0; i < dims[k]; ++i)
        o += (i ? ", " : "") + (k + 1 == dims.size() ? flat[at++] : shape(flat, dims, k + 1, at));
    return o + "]";
}

/// Draws everything inside a struct, union, bitset, list or map.
static std::string inside(DataP& d, const TypeP& t, int depth)
{
    traits<TypeDescriptor>::ref_type x {traits<TypeDescriptor>::make_shared()};
    ok(t->get_descriptor(x), "descriptor");
    std::string o;
    switch (t->get_kind())
    {
        case TK_STRUCTURE:
            for (auto& m : members(t))
            {
                // DynamicPubSubType writes an optional member as an ordinary one ("is_optional is not implemented yet")
                if (m->is_optional()) throw Bad("an optional member in a type built at run time");
                o += (o.empty() ? "" : ", ") + quote(m->name().to_string()) + ": " + fill(d, m->id(), m->type(), depth);
            }
            return "{" + o + "}";
        case TK_BITSET:
        {
            auto ms = members(t);
            for (size_t i = 0; i < ms.size(); ++i)
            {
                if (ms[i]->name().size() == 0) continue;
                uint32_t w = x->bound()[i];
                TypeKind k = plain(ms[i]->type())->get_kind();
                bool sign = k == TK_INT8 || k == TK_INT16 || k == TK_INT32 || k == TK_INT64;
                uint64_t raw = w == 64 ? rnd() : rnd() & ((uint64_t(1) << w) - 1);
                int64_t v = sign && w < 64 && (raw >> (w - 1)) ? int64_t(raw | ~((uint64_t(1) << w) - 1)) : int64_t(raw);
                set_int(d, ms[i]->id(), k, v);
                o += (o.empty() ? "" : ", ") + quote(ms[i]->name().to_string()) + ": " + (sign ? std::to_string(v) : std::to_string(raw));
            }
            return "{" + o + "}";
        }
        case TK_UNION:
        {
            std::vector<traits<MemberDescriptor>::ref_type> cases;
            for (auto& m : members(t)) if (!m->label().empty() || m->is_default_label()) cases.push_back(m);
            auto& m = cases[pick(cases.size())];
            std::string v = fill(d, m->id(), m->type(), depth);          // Fast DDS sets the discriminator to match
            TypeP dt = plain(x->discriminator_type());
            TypeKind k = dt->get_kind() == TK_ENUM ? plain(members(dt)[0]->type())->get_kind() : dt->get_kind();
            MemberId id = d->get_member_id_at_index(0);
            std::string is;
            bool b; int8_t i1; uint8_t u1; int16_t i2; uint16_t u2; int32_t i4; uint32_t u4; int64_t i8; uint64_t u8; char c; wchar_t w;
            eprosima::fastdds::rtps::octet y;
            switch (k)
            {
                case TK_BOOLEAN: ok(d->get_boolean_value(b, id), "disc"); is = b ? "true" : "false"; break;
                case TK_BYTE: ok(d->get_byte_value(y, id), "disc"); is = std::to_string(int(y)); break;
                case TK_INT8: ok(d->get_int8_value(i1, id), "disc"); is = std::to_string(i1); break;
                case TK_UINT8: ok(d->get_uint8_value(u1, id), "disc"); is = std::to_string(u1); break;
                case TK_INT16: ok(d->get_int16_value(i2, id), "disc"); is = std::to_string(i2); break;
                case TK_UINT16: ok(d->get_uint16_value(u2, id), "disc"); is = std::to_string(u2); break;
                case TK_INT32: ok(d->get_int32_value(i4, id), "disc"); is = std::to_string(i4); break;
                case TK_UINT32: ok(d->get_uint32_value(u4, id), "disc"); is = std::to_string(u4); break;
                case TK_INT64: ok(d->get_int64_value(i8, id), "disc"); is = std::to_string(i8); break;
                case TK_UINT64: ok(d->get_uint64_value(u8, id), "disc"); is = std::to_string(u8); break;
                case TK_CHAR8: ok(d->get_char8_value(c, id), "disc"); is = quote(std::string(1, c), true); break;
                case TK_CHAR16: ok(d->get_char16_value(w, id), "disc"); is = quote(std::string(1, char(w)), true); break;
                default: throw Bad("discriminator kind " + std::to_string(int(k)));
            }
            return "{\"_d\": " + is + ", " + quote(m->name().to_string()) + ": " + v + "}";
        }
        case TK_SEQUENCE:
        {
            uint32_t b = x->bound().empty() ? 0 : x->bound()[0];
            uint64_t n = depth > 5 ? 0 : pick(b && b < 5 ? b + 1 : 6);
            for (uint32_t i = 0; i < n; ++i) o += (i ? ", " : "") + fill(d, i, x->element_type(), depth);
            return "[" + o + "]";
        }
        case TK_ARRAY:
        {
            uint32_t n = 1;
            for (auto b : x->bound()) n *= b;
            std::vector<std::string> flat;
            for (uint32_t i = 0; i < n; ++i) flat.push_back(fill(d, i, x->element_type(), depth));
            size_t at = 0;
            return shape(flat, x->bound(), 0, at);
        }
        case TK_MAP:
        {
            uint32_t b = x->bound().empty() ? 0 : x->bound()[0];
            TypeKind k = plain(x->key_element_type())->get_kind();
            std::set<std::string> used;
            for (uint64_t n = pick(b && b < 4 ? b + 1 : 5); n; --n)
            {
                std::string key = k == TK_BOOLEAN ? (pick(2) ? "true" : "false") : k == TK_STRING8 || k == TK_STRING16 ? "k" + std::to_string(pick(99)) :
                        k == TK_CHAR8 || k == TK_CHAR16 ? std::string(1, char('a' + pick(26))) : std::to_string(pick(100));
                if (!used.insert(key).second) continue;
                MemberId id = d->get_member_id_by_name(key);
                if (id == MEMBER_ID_INVALID) throw Bad("map key kind " + std::to_string(int(k)));
                bool q = k == TK_STRING8 || k == TK_STRING16 || k == TK_CHAR8 || k == TK_CHAR16;
                o += (o.empty() ? "[" : ", [") + (q ? quote(key) : key) + ", " + fill(d, id, x->element_type(), depth) + "]";
            }
            return "{\"$map\": [" + o + "]}";
        }
        default: throw Bad("kind " + std::to_string(int(t->get_kind())));
    }
}

static const DataRepresentationId_t REP[] = {DataRepresentationId_t::XCDR2_DATA_REPRESENTATION, DataRepresentationId_t::XCDR_DATA_REPRESENTATION};

static void row(const char* made, const std::string& name, const std::string& file, int xcdr, const std::string& msgs)
{
    std::cout << "{\"made\": \"" << made << "\", \"type\": " << quote(name) << ", \"file\": " << quote(file) << ", \"xcdr\": " << xcdr
              << ", \"messages\": [" << msgs << "]}\n";
}

static void refused(const char* made, const std::string& name, const std::string& file, const std::string& why)
{
    std::cout << "{\"made\": \"" << made << "\", \"type\": " << quote(name) << ", \"file\": " << quote(file) << ", \"refused\": " << quote(why) << "}\n";
}

static std::string encode(TopicDataType& ps, const void* data, DataRepresentationId_t rep, SerializedPayload_t& p)
{
    p.reserve(ps.calculate_serialized_size(data, rep) + 64);
    if (!ps.serialize(data, p, rep)) throw Bad("serialize refused");
    return hex(p.data, p.length);
}

static TypeP from_idl(const std::string& file, const std::string& name)
{
    auto b = DynamicTypeBuilderFactory::get_instance()->create_type_w_uri(file, name, IncludePathSeq());
    if (!b) throw Bad("Fast DDS can't read this IDL");
    TypeP t = b->build();
    if (!t) throw Bad("Fast DDS can't build this type");
    return t;
}

static ExtensibilityKind extensibility(const std::string& s)
{
    return s == "final" ? ExtensibilityKind::FINAL : s == "appendable" ? ExtensibilityKind::APPENDABLE : ExtensibilityKind::MUTABLE;
}

using Types = std::map<std::string, TypeP>;
static TypeP made(traits<DynamicTypeBuilder>::ref_type b, const std::string& what)
{
    TypeP t = b ? b->build() : nullptr;
    if (!t) throw Bad("Fast DDS can't build " + what);
    return t;
}

static TypeP ref(std::istream& f, const Types& known)       // a member's type, as dds_fastdds_102.py's Idl.any writes it
{
    auto fac = DynamicTypeBuilderFactory::get_instance();
    std::string w;
    f >> w;
    uint32_t b;
    if (w == "p") { f >> b; return fac->get_primitive_type(TypeKind(b)); }
    if (w == "n") { f >> w; return known.at(w); }
    f >> b;
    if (w == "s") return made(fac->create_string_type(b ? b : uint32_t(LENGTH_UNLIMITED)), "a string");
    if (w == "q") return made(fac->create_sequence_type(ref(f, known), b ? b : uint32_t(LENGTH_UNLIMITED)), "a sequence");
    if (w == "a")
    {
        BoundSeq dims(b);
        for (auto& d : dims) f >> d;
        return made(fac->create_array_type(ref(f, known), dims), "an array");
    }
    TypeP key = ref(f, known), value = ref(f, known);
    return made(fac->create_map_type(key, value, b ? b : uint32_t(LENGTH_UNLIMITED)), "a map");
}

static void define(const std::string& kind, std::istream& f, Types& known)
{
    auto fac = DynamicTypeBuilderFactory::get_instance();
    traits<TypeDescriptor>::ref_type d {traits<TypeDescriptor>::make_shared()};
    std::string name, w;
    f >> name;
    d->name(name);
    uint32_t n, x, y;
    std::vector<traits<MemberDescriptor>::ref_type> ms;
    auto member = [&](const std::string& nm, TypeP t) { ms.push_back(traits<MemberDescriptor>::make_shared()); ms.back()->name(nm); ms.back()->type(t); };
    if (kind == "struct" || kind == "union")
    {
        f >> w >> n;
        d->kind(kind == "struct" ? TK_STRUCTURE : TK_UNION);
        d->extensibility_kind(extensibility(w));
        if (kind == "union") d->discriminator_type(fac->get_primitive_type(TK_INT32));
        for (uint32_t i = 0; i < n; ++i)
        {
            f >> w >> x;
            member(w, ref(f, known));
            if (kind == "struct") ms.back()->id(x);
            else { ms.back()->id(i + 1); ms.back()->label({int32_t(x)}); }
        }
    }
    else if (kind == "enum")
    {
        f >> x >> n;
        d->kind(TK_ENUM);
        for (uint32_t i = 0; i < n; ++i)
        {
            f >> w >> y;
            member(w, fac->get_primitive_type(x == 8 ? TK_INT8 : x == 16 ? TK_INT16 : TK_INT32));
            ms.back()->literal_value(std::to_string(y));
        }
    }
    else if (kind == "bitmask")
    {
        f >> x >> n;
        d->kind(TK_BITMASK);
        d->element_type(fac->get_primitive_type(TK_BOOLEAN));
        d->bound({x});
        for (uint32_t i = 0; i < n; ++i) { f >> w >> y; member(w, fac->get_primitive_type(TK_BOOLEAN)); ms.back()->position(uint16_t(y)); }
    }
    else if (kind == "bitset")
    {
        f >> n;
        d->kind(TK_BITSET);
        BoundSeq widths;
        for (uint32_t i = 0; i < n; ++i)
        {
            f >> w >> x >> y;
            widths.push_back(y);
            member(w, fac->get_primitive_type(y == 1 ? TK_BOOLEAN : y <= 8 ? TK_UINT8 : y <= 16 ? TK_UINT16 : y <= 32 ? TK_UINT32 : TK_UINT64));
            ms.back()->id(x);
        }
        d->bound(widths);
    }
    else throw Bad("a step that isn't one: " + kind);
    auto b = fac->create_type(d);
    if (!b) throw Bad("Fast DDS refused a " + kind);
    for (auto& m : ms) ok(b->add_member(m), ("a " + kind + "'s member").c_str());
    known[name] = made(b, "a " + kind);
}

static int runtime(const char* list)
{
    std::ifstream f(list);
    Types known;
    std::string bad, line;
    while (std::getline(f, line))
    {
        std::istringstream in(line);
        std::string kind, name, file;
        in >> kind;
        try
        {
            if (kind != "top") { if (bad.empty()) define(kind, in, known); continue; }
            in >> name >> file;
            if (!bad.empty()) throw Bad(bad);
            TypeP t = known.at(name);
            DynamicPubSubType ps(t);
            for (int r = 0; r < 2; ++r)
            {
                std::string msgs;
                for (int i = 0; i < 4; ++i)
                {
                    DataP d = DynamicDataFactory::get_instance()->create_data(t);
                    std::string want = inside(d, t, 0);
                    SerializedPayload_t p;
                    msgs += std::string(i ? ", " : "") + "[\"" + encode(ps, &d, REP[r], p) + "\", " + want + "]";
                }
                row("runtime", name, file, 2 - r, msgs);
            }
        }
        catch (std::exception& e)
        {
            if (kind == "top") refused("runtime", name, file, e.what());
            else bad = e.what();
        }
        if (kind == "top") { known.clear(); bad.clear(); }
    }
    return 0;
}

/// The other byte order, which Fast DDS's own writers never choose on this machine: the same generated code, told to.
static std::string big(Write write, const void* v, const SerializedPayload_t& little)
{
    using namespace eprosima::fastcdr;
    static const std::map<int, EncodingAlgorithmFlag> flags = {{1, EncodingAlgorithmFlag::PLAIN_CDR}, {3, EncodingAlgorithmFlag::PL_CDR},
        {7, EncodingAlgorithmFlag::PLAIN_CDR2}, {9, EncodingAlgorithmFlag::DELIMIT_CDR2}, {11, EncodingAlgorithmFlag::PL_CDR2}};
    std::vector<char> b(2 * little.length + 256);
    FastBuffer fb(b.data(), b.size());
    Cdr ser(fb, Cdr::BIG_ENDIANNESS, little.data[1] < 6 ? CdrVersion::XCDRv1 : CdrVersion::XCDRv2);
    ser.set_encoding_flag(flags.at(little.data[1]));
    ser.serialize_encapsulation();
    write(ser, v);
    ser.set_dds_cdr_options({0, 0});
    return hex(reinterpret_cast<unsigned char*>(b.data()), ser.get_serialized_data_length());
}

/// One type that fastddsgen turned into C++. Called by the units dds_fastdds_102.py writes, one per file of types.
void generated_one(TopicDataType* pubsub, Write write, Draw draw, const char* file, int rounds)
{
    TypeSupport ts(pubsub);
    const std::string name = ts->get_name();
    std::cout.flush();
    if (pid_t child = fork())                    // a type that brings Fast DDS down is reported, and the rest go on
    {
        int how = 0;
        waitpid(child, &how, 0);
        if (WIFSIGNALED(how)) refused("generated", name, file, "stops Fast DDS, signal " + std::to_string(WTERMSIG(how)));
        return;
    }
    try
    {
        TypeP t;
        if (!draw)
        {
            ts->register_type_object_representation();
            xtypes::TypeObject obj;
            auto& ids = ts->type_identifiers();              // the minimal one has hashes for names
            ok(DomainParticipantFactory::get_instance()->type_object_registry().get_type_object(
                ids.type_identifier1()._d() == xtypes::EK_COMPLETE ? ids.type_identifier1() : ids.type_identifier2(), obj), "type object");
            t = made(DynamicTypeBuilderFactory::get_instance()->create_type_w_type_object(obj), "it from its type object");
        }
        for (int r = 0; r < 2; ++r)
        {
            std::string le, be, rt;
            for (int i = 0; i < rounds; ++i)
            {
                std::shared_ptr<void> v(ts->create_data(), [&](void* x) { ts->delete_data(x); });
                std::string want, a, c = i ? ", " : "";
                SerializedPayload_t p, q;
                if (draw) want = draw(v.get());
                else
                {
                    DataP d = DynamicDataFactory::get_instance()->create_data(t);
                    DynamicPubSubType dyn(t);
                    want = inside(d, t, 0);
                    a = encode(dyn, &d, REP[r], p);
                    if (!ts->deserialize(p, v.get())) throw Bad("the generated code can't read the runtime type's message");
                }
                std::string b = encode(*ts.get(), v.get(), REP[r], q);
                le += c + "[\"" + b + "\", " + want + "]";
                be += c + "[\"" + big(write, v.get(), q) + "\", " + want + "]";
                if (!draw && a != b) rt += (rt.empty() ? "[\"" : ", [\"") + a + "\", " + want + "]";
            }
            row("generated", name, file, 2 - r, le);
            row("generated, big-endian", name, file, 2 - r, be);
            if (!rt.empty()) row("runtime, differing from generated", name, file, 2 - r, rt);
        }
    }
    catch (std::exception& e) { refused("generated", name, file, e.what()); }
    std::cout.flush();
    _exit(0);
}

void generated_all(int rounds);

// --- over a network ---------------------------------------------------------------------------------------------------
struct TopicIn { std::string name, type, idl; int xcdr; size_t columns; std::vector<std::pair<int64_t, std::vector<double>>> rows; };

static std::vector<TopicIn> topics(const char* in)         // "topic NAME TYPE IDL XCDR COLUMNS ROWS", then its rows: ns and doubles as bits
{
    std::ifstream f(in);
    std::vector<TopicIn> out;
    for (std::string w; f >> w;)
    {
        TopicIn t;
        size_t n;
        f >> t.name >> t.type >> t.idl >> t.xcdr >> t.columns >> n;
        if (w != "topic" || !f) throw Bad(std::string("can't read ") + in);
        for (size_t i = 0; i < n; ++i)
        {
            int64_t ns;
            f >> ns;
            std::vector<double> v(t.columns);
            for (auto& x : v) { uint64_t b; f >> b; std::memcpy(&x, &b, 8); }
            if (!f) throw Bad(std::string("can't read ") + in);
            t.rows.emplace_back(ns, v);
        }
        out.push_back(t);
    }
    return out;
}

/// Keeps a message's bytes as they arrived, which is what a recorder writes down.
struct Raw : DynamicPubSubType
{
    using DynamicPubSubType::DynamicPubSubType;
    struct Box { std::string bytes; };
    void* create_data() override { return new Box; }
    void delete_data(void* p) override { delete static_cast<Box*>(p); }
    bool deserialize(SerializedPayload_t& p, void* d) override { static_cast<Box*>(d)->bytes = hex(p.data, p.length); return true; }
};

static DomainParticipant* participant()
{
    DomainParticipantQos q;
    q.transport().use_builtin_transports = false;
    auto udp = std::make_shared<eprosima::fastdds::rtps::UDPv4TransportDescriptor>();
    udp->interfaceWhiteList.push_back("127.0.0.1");                      // this computer only
    q.transport().user_transports.push_back(udp);
    auto* p = DomainParticipantFactory::get_instance()->create_participant(103, q);
    if (!p) throw Bad("no participant");
    return p;
}

template <class Q> static void reliable(Q& q, int xcdr)
{
    q.reliability().kind = RELIABLE_RELIABILITY_QOS;
    q.durability().kind = TRANSIENT_LOCAL_DURABILITY_QOS;
    q.history().kind = KEEP_ALL_HISTORY_QOS;
    q.resource_limits().max_samples = 0;
    q.resource_limits().max_instances = 0;
    q.resource_limits().max_samples_per_instance = 0;
    q.representation().m_value = {xcdr == 2 ? DataRepresentationId_t::XCDR2_DATA_REPRESENTATION : DataRepresentationId_t::XCDR_DATA_REPRESENTATION};
}

static int send(const char* in)
{
    auto ts = topics(in);
    auto* dp = participant();
    auto* pub = dp->create_publisher(PUBLISHER_QOS_DEFAULT);
    struct One { int64_t ns; size_t t, r; };
    std::vector<One> order;
    std::vector<DataWriter*> w;
    std::vector<TypeP> types;
    for (size_t i = 0; i < ts.size(); ++i)
    {
        types.push_back(from_idl(ts[i].idl, ts[i].type));
        TypeSupport s(new DynamicPubSubType(types.back()));
        s.register_type(dp);
        DataWriterQos q = DATAWRITER_QOS_DEFAULT;
        reliable(q, ts[i].xcdr);
        q.reliability().max_blocking_time = {60, 0};
        w.push_back(pub->create_datawriter(dp->create_topic(ts[i].name, s.get_type_name(), TOPIC_QOS_DEFAULT), q));
        if (!w.back()) throw Bad("no writer for " + ts[i].name);
        for (size_t r = 0; r < ts[i].rows.size(); ++r) order.push_back({ts[i].rows[r].first, i, r});
    }
    std::stable_sort(order.begin(), order.end(), [](const One& a, const One& b) { return a.ns < b.ns; });
    for (auto* x : w)
        for (int k = 0;; ++k)
        {
            PublicationMatchedStatus m;
            x->get_publication_matched_status(m);
            if (m.current_count) break;
            if (k > 600) throw Bad("no receiver appeared");
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
    for (auto& o : order)
    {
        DataP d = DynamicDataFactory::get_instance()->create_data(types[o.t]);
        DataP st = d->loan_value(d->get_member_id_by_name("stamp"));
        ok(st->set_int32_value(st->get_member_id_by_name("sec"), int32_t(o.ns / 1000000000)), "sec");
        ok(st->set_uint32_value(st->get_member_id_by_name("nanosec"), uint32_t(o.ns % 1000000000)), "nanosec");
        ok(d->return_loaned_value(st), "stamp");
        ok(d->set_uint32_value(d->get_member_id_by_name("unit"), 1), "unit");
        ok(d->set_boolean_value(d->get_member_id_by_name("valid"), true), "valid");
        ok(d->set_string_value(d->get_member_id_by_name("note"), "ok"), "note");
        size_t k = 0;
        auto& v = ts[o.t].rows[o.r].second;
        for (auto& m : members(types[o.t]))
        {
            TypeP mt = plain(m->type());
            if (mt->get_kind() == TK_FLOAT64) ok(d->set_float64_value(m->id(), v.at(k++)), "a value");
            else if (mt->get_kind() == TK_ARRAY)
            {
                traits<TypeDescriptor>::ref_type x {traits<TypeDescriptor>::make_shared()};
                ok(mt->get_descriptor(x), "array");
                DataP a = d->loan_value(m->id());
                for (uint32_t i = 0; i < x->bound()[0]; ++i) ok(a->set_float64_value(i, v.at(k++)), "a list's value");
                ok(d->return_loaned_value(a), "a list");
            }
        }
        if (k != v.size()) throw Bad("a row with other columns");
        ok(w[o.t]->write_w_timestamp(&d, HANDLE_NIL, eprosima::fastdds::dds::Time_t(int32_t(o.ns / 1000000000), uint32_t(o.ns % 1000000000))), "write");
    }
    for (auto* x : w) ok(x->wait_for_acknowledgments({60, 0}), "acknowledgments");
    std::this_thread::sleep_for(std::chrono::seconds(1));
    return 0;
}

static int receive(const char* in, size_t want)
{
    auto ts = topics(in);
    auto* dp = participant();
    auto* sub = dp->create_subscriber(SUBSCRIBER_QOS_DEFAULT);
    std::vector<DataReader*> rd;
    for (auto& t : ts)
    {
        TypeSupport s(new Raw(from_idl(t.idl, t.type)));
        s.register_type(dp);
        DataReaderQos q = DATAREADER_QOS_DEFAULT;
        reliable(q, t.xcdr);
        rd.push_back(sub->create_datareader(dp->create_topic(t.name, s.get_type_name(), TOPIC_QOS_DEFAULT), q));
        if (!rd.back()) throw Bad("no reader for " + t.name);
    }
    size_t got = 0;
    auto last = std::chrono::steady_clock::now();
    while (got < want && std::chrono::steady_clock::now() - last < std::chrono::seconds(60))
    {
        for (size_t i = 0; i < rd.size(); ++i)
        {
            Raw::Box b;
            SampleInfo info;
            while (rd[i]->take_next_sample(&b, &info) == RETCODE_OK)
                if (info.valid_data)
                {
                    std::cout << ts[i].name << " " << info.source_timestamp.to_ns() << " " << b.bytes << "\n";
                    ++got;
                    last = std::chrono::steady_clock::now();
                }
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    return got == want ? 0 : 3;
}

int main(int n, char** a)
{
    const std::string cmd = n > 1 ? a[1] : "";
    try
    {
        if (cmd == "runtime" && n == 4) { rnd.seed(std::stoull(a[3])); return runtime(a[2]); }
        if (cmd == "generated" && n == 4) { rnd.seed(std::stoull(a[2])); generated_all(std::stoi(a[3])); return 0; }
        if (cmd == "send" && n == 3) return send(a[2]);
        if (cmd == "receive" && n == 4) return receive(a[2], std::stoull(a[3]));
    }
    catch (std::exception& e) { std::cerr << e.what() << "\n"; return 1; }
    std::cerr << "see stress/dds_fastdds_102.py\n";
    return 2;
}
