// fm_stations.cpp
#include "fm_stations.h"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <map>
#include <stdexcept>

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kEarthRadiusM = 6371008.8;
constexpr double deg2rad(double d) { return d * kPi / 180.0; }
constexpr double rad2deg(double r) { return r * 180.0 / kPi; }

std::string trim(const std::string& s) {
    std::size_t b = 0, e = s.size();
    while (b < e && std::isspace(static_cast<unsigned char>(s[b]))) ++b;
    while (e > b && std::isspace(static_cast<unsigned char>(s[e - 1]))) --e;
    return s.substr(b, e - b);
}

std::string upper(std::string s) {
    for (char& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}

// RFC-4180-ish single-line split: handles quoted fields, commas inside quotes, "" escapes.
std::vector<std::string> split_csv_line(const std::string& line) {
    std::vector<std::string> out;
    std::string cur;
    bool in_quotes = false;
    for (std::size_t i = 0; i < line.size(); ++i) {
        const char c = line[i];
        if (in_quotes) {
            if (c == '"') {
                if (i + 1 < line.size() && line[i + 1] == '"') { cur += '"'; ++i; }
                else in_quotes = false;
            } else {
                cur += c;
            }
        } else if (c == '"') {
            in_quotes = true;
        } else if (c == ',') {
            out.push_back(cur);
            cur.clear();
        } else {
            cur += c;
        }
    }
    out.push_back(cur);
    return out;
}

// Parse a fully-consumed finite double. Returns false on empty / non-numeric / non-finite.
bool parse_double(const std::string& raw, double& out) {
    const std::string s = trim(raw);
    if (s.empty()) return false;
    char* end = nullptr;
    const double v = std::strtod(s.c_str(), &end);
    if (end == s.c_str() || *end != '\0' || !std::isfinite(v)) return false;
    out = v;
    return true;
}

}  // namespace

double haversine_distance_m(double lat1, double lon1, double lat2, double lon2) {
    const double p1 = deg2rad(lat1), p2 = deg2rad(lat2);
    const double dp = p2 - p1, dl = deg2rad(lon2 - lon1);
    const double a = std::sin(dp / 2) * std::sin(dp / 2) +
                     std::cos(p1) * std::cos(p2) * std::sin(dl / 2) * std::sin(dl / 2);
    return 2.0 * kEarthRadiusM * std::asin(std::min(1.0, std::sqrt(a)));
}

double initial_bearing_deg(double lat1, double lon1, double lat2, double lon2) {
    const double p1 = deg2rad(lat1), p2 = deg2rad(lat2), dl = deg2rad(lon2 - lon1);
    const double y = std::sin(dl) * std::cos(p2);
    const double x = std::cos(p1) * std::sin(p2) - std::sin(p1) * std::cos(p2) * std::cos(dl);
    double b = rad2deg(std::atan2(y, x));  // (-180, 180]
    if (b >= 180.0) b -= 360.0;
    return b;
}

StationLoadResult load_fm_stations(const std::filesystem::path& csv_path,
                                   const StationLoadOptions& opts) {
    std::ifstream in(csv_path);
    if (!in) throw std::runtime_error("cannot open station CSV: " + csv_path.string());

    std::string line;
    if (!std::getline(in, line)) throw std::runtime_error("station CSV is empty: " + csv_path.string());
    if (line.size() >= 3 && static_cast<unsigned char>(line[0]) == 0xEF &&
        static_cast<unsigned char>(line[1]) == 0xBB && static_cast<unsigned char>(line[2]) == 0xBF) {
        line.erase(0, 3);  // UTF-8 BOM
    }
    if (!line.empty() && line.back() == '\r') line.pop_back();

    std::map<std::string, std::size_t> col;
    {
        const auto names = split_csv_line(line);
        for (std::size_t i = 0; i < names.size(); ++i) col[trim(names[i])] = i;
    }
    for (const char* req : {"freq_mhz", "callsign", "lat", "lon", "erp_kw"}) {
        if (!col.count(req)) {
            throw std::runtime_error(std::string("station CSV missing required column '") + req + "'");
        }
    }

    auto field = [&](const std::vector<std::string>& f, const char* name) -> std::string {
        auto it = col.find(name);
        if (it == col.end() || it->second >= f.size()) return "";
        return trim(f[it->second]);
    };

    StationLoadResult res;
    std::size_t line_no = 1;
    while (std::getline(in, line)) {
        ++line_no;
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (trim(line).empty()) continue;
        ++res.rows_read;

        const auto f = split_csv_line(line);
        FmStation s;
        s.callsign = field(f, "callsign");

        auto skip = [&](const std::string& why) {
            ++res.rows_skipped;
            res.warnings.push_back("line " + std::to_string(line_no) + " (" +
                                   (s.callsign.empty() ? "?" : s.callsign) + "): " + why);
        };

        if (!parse_double(field(f, "freq_mhz"), s.freq_mhz) || s.freq_mhz <= 0.0) { skip("bad freq_mhz"); continue; }
        if (!parse_double(field(f, "lat"), s.lat) || s.lat < -90.0 || s.lat > 90.0) { skip("bad lat"); continue; }
        if (!parse_double(field(f, "lon"), s.lon) || s.lon < -180.0 || s.lon > 180.0) { skip("bad lon"); continue; }
        if (!parse_double(field(f, "erp_kw"), s.erp_kw) || s.erp_kw <= 0.0) { skip("missing or non-positive erp_kw"); continue; }

        s.station_name = field(f, "station_name");
        s.city = field(f, "city");
        s.fcc_class = field(f, "fcc_class");
        s.fcc_status = field(f, "fcc_status");
        if (!parse_double(field(f, "haat_m"), s.haat_m)) s.haat_m = 0.0;
        double fid = 0.0;
        if (parse_double(field(f, "facility_id"), fid)) s.facility_id = static_cast<long>(fid);
        s.use_for_aoa = upper(field(f, "use_for_aoa")) == "YES";

        if (opts.only_use_for_aoa && !s.use_for_aoa) { ++res.rows_filtered; continue; }
        res.stations.push_back(std::move(s));
    }
    return res;
}

std::vector<RadioWave> make_radio_waves(const std::vector<FmStation>& stations,
                                        double rx_lat, double rx_lon) {
    std::vector<RadioWave> waves;
    waves.reserve(stations.size());
    for (const FmStation& s : stations) {
        RadioWave w;
        w.callsign = s.callsign;
        w.freq_hz = s.freq_mhz * 1e6;
        w.wavelength_m = kSpeedOfLight / w.freq_hz;
        w.erp_w = s.erp_kw * 1000.0;
        w.tx_lat = s.lat;
        w.tx_lon = s.lon;
        w.haat_m = s.haat_m;
        w.distance_m = haversine_distance_m(rx_lat, rx_lon, s.lat, s.lon);
        w.bearing_deg = initial_bearing_deg(rx_lat, rx_lon, s.lat, s.lon);
        waves.push_back(std::move(w));
    }
    return waves;
}