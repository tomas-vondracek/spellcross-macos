#pragma once
#include <iosfwd>
#include <string>
#include <vector>

class StrategicLevelFrame;

// Translate one-based public roster rows into concrete controller assignments.
class CampaignHierarchy {
    enum class Kind { Post, Appoint, Clear, Select };
    struct Choice {
        std::string label;
        Kind kind;
        std::string slot;
        int row = 0;
    };
    StrategicLevelFrame& frame;
    std::vector<Choice> choices;
public:
    explicit CampaignHierarchy(StrategicLevelFrame& frame);
    const std::vector<Choice>& observe(std::ostream& out);
    void dispatch(int index);
    static void checkBrigade(const StrategicLevelFrame& source, std::ostream& out);
};
