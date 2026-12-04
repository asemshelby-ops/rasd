"""The demo scene in one place: who is where, which files, which words.

Everything here is invented: the person, the visa number (it starts with
999000), the hotels. The pages, the replay and the scenario card all read the
scene from here, so they cannot drift apart.
"""

from pathlib import Path

SCENE_DIR = Path(__file__).resolve().parent / "scene"

# The hotel whose company office (the service company's desk in the lobby) sends this scene. The pilgrim's own hotel is a different one.
REPORTING_HOTEL = "برج السكينة"

COUNTER_FILE = "01_counter_arabic.wav"
COUNTER_NOTE = (
    "السلام عليكم، معكم موظف مكتب الشركة. عندنا حاج كبير في السن واقف عند مكتبنا، تايه وما يعرف فندقه، "
    "ما يتكلم عربي، يتكلم أردو بس، وما هو من حجاج شركتنا."
)
PILGRIM_FILE = "02_pilgrim_urdu.wav"
PILGRIM_NOTE = (
    "السلام علیکم، میرا نام زاہد کریم ہے۔ میں راستہ بھول گیا ہوں، مجھے اپنے ہوٹل کا نام یاد نہیں۔ "
    "میں اکیلا ہوں، میری مدد کریں۔"
)

# What the pilgrim's note means, for the people in the hall who do not read Urdu.
PILGRIM_NOTE_MEANING = "السلام عليكم، اسمي زاهد كريم. ضللت الطريق ولا أتذكر اسم فندقي. أنا وحدي، ساعدوني."

# What is printed on the mock card. The holder is one of the invented people in data/simulated_elm.json.
CARD_FILE = "mock_card.png"
CARD_NAME = "ZAHID KARIM"
CARD_VISA = "9990007788"
CARD_MARKS = ("SPECIMEN", "نموذج تجريبي")

# The ministry ticket of the scene (SIMULATED: no link to any ministry system). The number, the centres
# and the counts are all invented. Each centre: (centre number, pilgrims, its own deadline in minutes
# after the ticket is entered, or None for the ministry's). One centre is due after 2 minutes, so it is
# in the overdue column by the time the presenter reaches it.
TICKET_NUMBER = "تجريبية-0417"
TICKET_KIND = "housing_confirmation"
TICKET_HOURS = 6  # the ministry's deadline, after the ticket is entered
TICKET_CENTRES = [
    (101, 120, None), (102, 45, None), (103, 180, None), (104, 60, 2), (105, 35, None),
    (106, 95, None), (107, 150, None), (108, 72, None), (109, 88, None),
]  # fmt: skip
