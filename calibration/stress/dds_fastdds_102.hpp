// stress/dds_fastdds_102.hpp -- what dds_fastdds_102.cpp shares with the units dds_fastdds_102.py writes for eProsima's types.
#pragma once
#include <array>
#include <map>
#include <string>
#include <type_traits>
#include <vector>

#include <fastcdr/Cdr.h>
#include <fastcdr/cdr/fixed_size_string.hpp>
#include <fastcdr/xcdr/external.hpp>
#include <fastcdr/xcdr/optional.hpp>
#include <fastdds/dds/topic/TopicDataType.hpp>

using Write = void (*)(eprosima::fastcdr::Cdr&, const void*);     // the generated code's own encoder
using Draw = std::string (*)(void*);                              // sets an object's members, and says what it set
void generated_one(eprosima::fastdds::dds::TopicDataType*, Write, Draw, const char* file, int rounds);

uint64_t pick(uint64_t n);
double real(bool single);
std::string num(double x);
std::string text(bool bounded, uint32_t bound);
std::string quote(const std::string& s, bool byte = false);

// Types with optional, @external or forward-declared parts are set here member by member, in the generated class itself:
// the types Fast DDS builds at run time can't have them.
template <class T> std::enable_if_t<std::is_class_v<T>, std::string> draw(T&);      // a nested type: its unit defines this
template <class T> std::enable_if_t<std::is_arithmetic_v<T>, std::string> draw(T& v)
{
    if constexpr (std::is_same_v<T, bool>) { v = pick(2); return v ? "true" : "false"; }
    else if constexpr (std::is_same_v<T, char> || std::is_same_v<T, wchar_t>) { v = T(32 + pick(95)); return quote(std::string(1, char(v))); }
    else if constexpr (std::is_floating_point_v<T>) { v = T(real(sizeof(T) == 4)); return num(double(v)); }
    else { v = T(pick(uint64_t(-1))); return std::to_string(v); }
}
template <class T> std::string draw(std::map<std::wstring, T>&);
template <class K, class T> std::string draw(std::map<K, T>&);
inline std::string draw(std::string& v) { v = text(false, 0); return quote(v); }
inline std::string draw(std::wstring& v) { const std::string s = text(false, 0); v.assign(s.begin(), s.end()); return quote(s); }
template <class T> std::enable_if_t<std::is_enum_v<T>, std::string> draw(T& v) { v = T(pick(2)); return std::to_string(int64_t(v)); }
template <size_t N> std::string draw(eprosima::fastcdr::fixed_string<N>& v) { const std::string s = text(true, N); v = s; return quote(s); }
template <class T> std::string several(T& v)
{
    std::string o;
    for (auto& x : v) o += (o.empty() ? "" : ", ") + draw(x);
    return "[" + o + "]";
}
template <class T> std::string draw(std::vector<T>& v) { v.resize(pick(5)); return several(v); }
template <class T, size_t N> std::string draw(std::array<T, N>& v) { return several(v); }
template <class T> std::string draw(std::map<std::wstring, T>& v)       // types built at run time lose a wide key
{
    std::string o;
    for (uint64_t n = pick(4); n; --n)
    {
        std::wstring k;
        const std::string s = draw(k);
        if (v.count(k)) continue;
        o += (o.empty() ? "[" : ", [") + s + ", " + draw(v[k]) + "]";
    }
    return "{\"$map\": [" + o + "]}";
}
template <class K, class T> std::string draw(std::map<K, T>& v)
{
    std::string o;
    for (uint64_t n = pick(4); n; --n)
    {
        K k = K(pick(1000));
        if (v.count(k)) continue;
        o += (o.empty() ? "[" : ", [") + std::to_string(k) + ", " + draw(v[k]) + "]";
    }
    return "{\"$map\": [" + o + "]}";
}
template <class T> std::string draw(eprosima::fastcdr::external<T>& v)
{
    v = eprosima::fastcdr::external<T>(new T());
    return draw(*v);
}
template <class T> std::string draw(eprosima::fastcdr::optional<T>& v)
{
    if (pick(5) < 2) { v.reset(); return "null"; }
    v = T();
    return draw(v.value());
}
