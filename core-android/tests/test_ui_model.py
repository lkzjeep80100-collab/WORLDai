from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from ui_model import Bounds, UIHierarchy

xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout"
        package="com.example" content-desc="" clickable="false" enabled="true"
        scrollable="false" bounds="[0,0][1080,2400]">
    <node index="0" text="Continue" resource-id="com.example:id/continue"
          class="android.widget.Button" package="com.example" content-desc=""
          clickable="true" enabled="true" scrollable="false"
          bounds="[100,300][500,420]" />
    <node index="1" text="" resource-id="com.example:id/search"
          class="android.widget.EditText" package="com.example"
          content-desc="Search" clickable="true" enabled="true"
          scrollable="false" bounds="[50,500][900,620]" />
  </node>
</hierarchy>
"""

hierarchy = UIHierarchy.from_xml(xml)
assert len(hierarchy.nodes) == 3
assert len(hierarchy.clickable_nodes()) == 2
button = hierarchy.find(text="Continue")[0]
assert button.bounds == Bounds(100, 300, 500, 420)
assert button.bounds.center == (300, 360)
assert hierarchy.find(content_desc="Search")[0].resource_id.endswith("search")
assert hierarchy.find(text="cont", exact=False)[0].text == "Continue"
print("ANDROID UI XML PARSING: OK")
print("ANDROID UI NODE SELECTION: OK")
print("ANDROID UI MODEL: PASS")
