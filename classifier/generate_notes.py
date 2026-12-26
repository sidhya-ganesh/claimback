"""Writes template-based seller notes for training the note classifier.

Run: python -m classifier.generate_notes
Saves data/notes_train.jsonl and data/notes_val.jsonl.

Each label has 20 scenarios, and each scenario makes 6 notes. A whole scenario goes to
either train or val, so val measures situations the model hasn't seen.
"""
import json
import random
import re
from itertools import cycle

LABELS = ["lost", "damaged", "missing_contents", "perishable_spoiled", "not_a_claim"]
TRAIN_FILE = "data/notes_train.jsonl"
VAL_FILE = "data/notes_val.jsonl"
VOICES = ["seller", "customer", "short", "rant", "seller", "customer"]    # one note each per scenario
VAL_SCENARIOS = 3                 # of 20 per label = 15%

SLOTS = {
    "item": ["mug", "scarf", "necklace", "phone case", "candle", "art print", "tote bag", "vinyl record",
             "picture frame", "board game", "wallet", "notebook set", "hoodie", "vase", "keychain"],
    "frag": ["mug", "vase", "picture frame", "candle jar", "snow globe", "ceramic bowl", "teapot", "ornament"],
    "small": ["earrings", "stickers", "enamel pins", "charms", "beads", "buttons", "guitar picks"],
    "food": ["cheesecake", "fudge", "banana bread", "caramel box", "cheese", "salmon", "soup kit"],
    "plant": ["succulent", "pothos", "orchid", "fern", "monstera", "rose bush"],
}

# label -> scenarios. "s" is written by the seller, "c" is the customer's own words.
# "hard" marks the cases that set a labeling rule, so they always go to train.
SCENARIOS = {
    "lost": [
        {"hard": True, "s": ["Tracking says delivered but customer never got it", "USPS marked the {item} delivered, buyer swears nothing came"],
         "c": ["it says delivered but I never got my {item}", "The app shows delivered and there is nothing on my porch"]},
        {"s": ["Tracking hasn't moved in 3 weeks", "No scans on the {item} for almost a month now"],
         "c": ["the tracking for my {item} has been frozen for weeks", "nothing has updated on the tracking since last month"]},
        {"s": ["Stuck at the same sorting facility for over 20 days", "The {item} got to the regional facility a month ago and never left"],
         "c": ["my {item} has been sitting at some distribution center for 4 weeks", "tracking says it's at a facility and it's said that for almost a month"]},
        {"s": ["Accepted at the post office and then never scanned again, that was 5 weeks ago", "One acceptance scan for the {item} last month and then silence"],
         "c": ["it was accepted at your post office over a month ago and there's been nothing since", "only one scan on my {item} from five weeks back"]},
        {"s": ["USPS opened a search for the {item} and couldn't find it", "Missing mail search came back with nothing"],
         "c": ["the post office told me they searched and can't locate my {item}", "my local branch says they looked everywhere and don't have it"]},
        {"s": ["Carrier admits they left the {item} at some other house and can't get it back", "Misdelivered to a wrong address, the people there say they don't have it"],
         "c": ["mail carrier says he dropped my {item} at the wrong house and now nobody can find it", "my package went to another street and it's gone"]},
        {"s": ["Whole package vanished somewhere between Memphis and Atlanta", "The {item} left one hub and never showed up at the next, 25 days and counting"],
         "c": ["it left Memphis weeks ago and never made it to the next stop", "my {item} disappeared between two cities according to the tracking"]},
        {"s": ["Buyer says the {food} never came at all, no box, nothing", "The {food} was supposed to be there 3 weeks ago and it never turned up"],
         "c": ["I never received the {food}, it's been weeks", "no {food} ever got here"]},
        {"s": ["Customer has been waiting since last month and still no {item}", "Over a month and the {item} still hasn't reached the buyer"],
         "c": ["I've been waiting over a month and my {item} still isn't here", "where is my {item}? ordered it 5 weeks ago and nothing has come"]},
        {"s": ["Mailed two boxes the same day, one made it and the other was never seen again", "Shipped the order as 2 parcels and the second parcel is gone, no scans in weeks"],
         "c": ["only one of the two packages got here, the other one has had no tracking for a month", "the first box came but the second box never did"]},
        {"s": ["USPS says the {item} is presumed lost", "Clerk at the counter told me the {item} is most likely lost for good"],
         "c": ["usps told me on the phone that my {item} is lost", "post office said to treat the package as lost"]},
        {"s": ["Says in transit arriving late, it has said that for 30 days", "The {item} has been 'arriving late' for a full month"],
         "c": ["it keeps saying arriving late every day for the last month", "still says in transit after 32 days, I don't think my {item} is coming"]},
        {"s": ["Was supposed to be returned to me but the return never reached me either, 6 weeks now", "The {item} was marked return to sender and then disappeared on the way back"],
         "c": ["they said it was being sent back to you a month and a half ago, did you ever get it? I sure didn't", "tracking said return to sender weeks ago and then it just stopped"]},
        {"s": ["Delivery photo shows a door that isn't the buyer's and nobody has the {item}", "Proof of delivery is a photo of some random porch, package is gone"],
         "c": ["the delivery picture isn't my house and I can't find my {item} anywhere", "that photo is not my door, I asked all the neighbors and no one has it"]},
        {"s": ["GPS on the delivery scan is 4 miles from the buyer's house, never recovered", "Scanned delivered across town and the {item} hasn't been found"],
         "c": ["the post office says it was delivered miles from here and they can't recover it", "they scanned my {item} at a totally different place and it's gone"]},
        {"s": ["Live {plant} never made it to the buyer, last scan was a month ago", "The {plant} is gone, no movement in 4 weeks"],
         "c": ["my {plant} never came, tracking died weeks ago", "never got the {plant} I ordered last month"]},
        {"s": ["Mailbox was empty when the buyer looked right after the delivered scan, still nothing 2 weeks later", "Marked left in mailbox but the {item} wasn't there and hasn't shown up since"],
         "c": ["it said left in mailbox, I checked right away and it was empty", "says in the mailbox but there was no package in there and still isn't"]},
        {"s": ["Expected delivery was the 2nd, it's been weeks and nobody at USPS knows where it is", "Nobody at USPS can tell me where the {item} is, it's been a month"],
         "c": ["I called usps four times and no one can tell me where my {item} is", "no one knows where my package is and it's weeks overdue"]},
        {"s": ["Had to send a replacement {item} because the first one never got there", "Already reshipped, the original {item} never arrived"],
         "c": ["thanks for sending another, the first {item} still never showed", "the original never got to me so I need a new one"]},
        {"s": ["Dropped it in the blue bin with 5 others, the other 5 got there and this one never did", "Every order from that day was delivered except the {item}, no trace of it"],
         "c": ["my friend ordered the same day and got hers weeks ago, mine never came", "everyone else got theirs, my {item} never arrived"]},
    ],
    "damaged": [
        {"s": ["Item arrived cracked", "The {frag} got there with a big crack down the side"],
         "c": ["my {frag} is cracked", "opened it up and there's a crack all the way through the {frag}"]},
        {"s": ["Box showed up soaked and the {frag} inside was in pieces", "Package was wet and the {frag} was smashed"],
         "c": ["the box was dripping wet and the {frag} is broken", "everything was soaked and my {frag} was in pieces"]},
        {"s": ["Corner of the box was crushed and the {frag} chipped", "Box was caved in and it took a chunk out of the {frag}"],
         "c": ["the corner was smashed in and now the {frag} has a chip", "one side of the box was flattened and my {frag} is chipped"]},
        {"s": ["Handle snapped off the mug in transit", "Buyer got the mug with the handle broken off"],
         "c": ["the handle came off my mug, it was loose in the box", "my mug got here without its handle attached, it's snapped"]},
        {"s": ["Glass shattered, the buyer cut a finger opening it", "Glass on the {frag} shattered everywhere"],
         "c": ["there was broken glass all over when I opened it", "careful, the glass was shattered and I nicked my hand"]},
        {"s": ["Vinyl record arrived warped and won't play", "The record is bent, package was obviously left somewhere hot"],
         "c": ["the record is warped and it skips", "my record came bent like a bowl"]},
        {"s": ["Art print was folded in half by the carrier even though it said do not bend", "Print has a crease right down the middle, mailer was bent"],
         "c": ["my print has a huge crease in it", "the mailman folded my print to fit it in the box and it's ruined"]},
        {"s": ["Scarf came with a big grease stain from whatever got on the package", "Water got in and stained the tote bag"],
         "c": ["there's a dirty oily stain on my scarf, the package had it too", "the bag has water marks all over it, it's ruined"]},
        {"s": ["Looks like a machine ripped the mailer and tore the hoodie", "Sorting machine chewed the package and the hoodie has a hole in it"],
         "c": ["the envelope was shredded and my hoodie has a rip", "my hoodie has a hole where the package was torn"]},
        {"s": ["Lamp doesn't turn on anymore, the base is dented from a drop", "It worked when I packed it, got there dented and dead"],
         "c": ["the lamp is dented and won't switch on", "it won't power on and there's a dent in the side"]},
        {"s": ["Everything was in the box but the {frag} is broken", "Nothing missing, but the {frag} is busted"],
         "c": ["all the pieces are here but the {frag} is broken", "I got everything I ordered but the {frag} is broken"]},
        {"s": ["Box looked perfect but the {frag} inside was broken", "No marks on the outside at all and still the {frag} came broken"],
         "c": ["the box was fine but the {frag} was broken when I unwrapped it", "outside looked ok, inside my {frag} is in two pieces"]},
        {"s": ["Arrived 4 days late and broken on top of it", "The {frag} was late and then it turned out to be smashed"],
         "c": ["first it was late and now I see the {frag} is broken", "took forever and the {frag} got here smashed"]},
        {"s": ["Pot was cracked but the {plant} is alive and healthy", "The {plant} is doing fine, the ceramic pot didn't survive though"],
         "c": ["the {plant} looks great but the pot broke", "pot is in pieces, luckily the {plant} is ok"]},
        {"s": ["One of the four plates in the set was broken, the other three are ok", "Set of 6 glasses, 2 got there broken"],
         "c": ["two of the glasses in the set are broken", "one plate is broken, the rest are fine"]},
        {"s": ["The lotion bottle burst and ruined the gift set", "Lotion leaked all over the gift set, cap cracked in shipping"],
         "c": ["the lotion bottle burst and got on everything", "the cap was cracked and it leaked all over the rest of my order"]},
        {"s": ["Box looked like it was run over, {frag} is flat garbage now", "Package had a tire mark on it, {frag} destroyed"],
         "c": ["it looks like a truck drove over it, my {frag} is destroyed", "there is a literal tire track on the box and the {frag} is dust"]},
        {"s": ["Paint is scratched off the {frag}, box had a hole punched through it", "Something poked through the box and scratched the {frag} badly"],
         "c": ["there's a deep scratch on the {frag} right where the box had a hole", "a hole in the box lines up with a gouge in my {frag}"]},
        {"s": ["Card had a bent corner, sleeve was crushed, it's worth way less now", "Collectible card got creased in the mail"],
         "c": ["the card I bought has a bent corner from shipping", "my card was mint in your photos and it's creased now"]},
        {"s": ["Wood shelf split along the grain, one end of the box was smashed", "Shelf arrived split in two"],
         "c": ["the shelf is split and I can't hang it", "my shelf came in with a big split, someone must have dropped it"]},
    ],
    "missing_contents": [
        {"hard": True, "s": ["Box arrived but the {small} weren't inside", "Customer got the box, no {small} in it"],
         "c": ["the box came but my {small} weren't in it", "I opened it and there were no {small}"]},
        {"s": ["Box arrived taped back up and half empty", "Somebody opened it and re-taped it, half the order is gone"],
         "c": ["the box had been retaped and half my stuff is gone", "it looks like someone opened it, half of it is missing"]},
        {"s": ["Envelope was empty when it got there", "Buyer got an empty mailer"],
         "c": ["the envelope you sent is empty", "I got an envelope with nothing in it"]},
        {"s": ["Mailer was ripped open and the {small} fell out somewhere", "Torn bag, {small} gone"],
         "c": ["the bag had a rip in it and the {small} are gone", "package was torn open and my {small} must have fallen out"]},
        {"s": ["Customer got the box but one item was missing, I know I packed all 3", "Packed 3 things and only 2 were in there when it was delivered"],
         "c": ["I ordered three things and only two were in the box", "one of the items isn't in the package"]},
        {"s": ["Weight at drop off was 2 lb, at delivery it was 6 oz, contents were gone", "Package weighed way less on arrival and the {item} wasn't in it"],
         "c": ["the box felt really light and the {item} wasn't in there", "box weighed nothing, no {item} inside"]},
        {"s": ["Just packing paper in the box, no {item}", "Buyer sent a photo of the box with only bubble wrap in it"],
         "c": ["all that was in the box was bubble wrap", "there's nothing but packing paper in here, where's the {item}"]},
        {"s": ["Seal was cut and the {item} was taken out", "Pretty sure the {item} was stolen out of the box, the tape was sliced"],
         "c": ["the tape was sliced and someone took the {item}", "somebody stole the {item} out of my package before I got it"]},
        {"s": ["USPS delivered it in a 'we care' bag with the {item} gone", "Came in one of those plastic sorry bags from USPS, just the torn box and no {item}"],
         "c": ["it came in a plastic usps bag with an apology and no {item}", "the post office put my torn package in a bag and the {item} isn't in it"]},
        {"s": ["{food} order had 4 packs, only 1 was in the box when it got there", "Box of {food} got there with most of the packs missing"],
         "c": ["only got one pack of the {food}, there should be four", "most of the {food} wasn't in the box, what was there tasted great"]},
        {"s": ["Box was crushed and split open, the {small} are missing", "Smashed box, split at the seam, {small} not in it"],
         "c": ["box was smashed and open on one side and the {small} aren't in there", "the box split and the {small} are missing"]},
        {"s": ["Necklace box was there but no necklace in it", "Jewelry box got delivered with nothing in it"],
         "c": ["the little jewelry box is here but the necklace isn't", "opened the gift box and the necklace was gone"]},
        {"s": ["Charger was missing from the package, camera was there", "Camera made it but the lens that was packed with it is gone"],
         "c": ["I got the camera but there's no lens in the box", "charger isn't in the package"]},
        {"s": ["Tracking says delivered and it was, but the {item} was not in the package", "Delivered on time, only problem is the {item} is gone from the box"],
         "c": ["package got here on time but the {item} isn't in it", "yes it was delivered, no the {item} was not inside"]},
        {"s": ["The {small} are missing and the mug that was in there with them is fine", "Mug got there ok but the {small} packed next to it are gone"],
         "c": ["the mug is perfect but there were no {small} in the box", "mug is here, {small} are not"]},
        {"s": ["Sent 12 {small}, buyer counted 5", "Buyer says 7 of the 12 {small} are missing, bag had a hole"],
         "c": ["I counted 5 {small} and I paid for 12", "I'm short 7 {small}, the bag has a hole in it"]},
        {"s": ["Someone swapped it for a rock, no joke, the {item} is gone", "There was a random brick in the box instead of the {item}, it was tampered with"],
         "c": ["there is a ROCK in the box and no {item}, the tape was cut", "someone took my {item} and put an old magazine in the box"]},
        {"s": ["Top layer was there, the bottom layer of the order is gone and the box has a hole", "Hole in the bottom of the box, half the order fell out"],
         "c": ["there's a hole in the bottom of the box and some of my order is gone", "stuff fell out through the bottom, I only got part of it"]},
        {"s": ["Plant pot arrived with no {plant}, box was open", "The {plant} was gone from the box, only the pot was left"],
         "c": ["I got a pot with no {plant} in it", "box was open and the {plant} is gone"]},
        {"s": ["Gift card was gone from the envelope, just the greeting card left", "Greeting card made it, the gift card in it did not"],
         "c": ["the card came but the gift card that should be in it is gone", "no gift card in the envelope and it looked like it had been opened"]},
    ],
    "perishable_spoiled": [
        {"hard": True, "s": ["Cookies showed up melted", "Chocolate chip cookies melted into one blob"],
         "c": ["my cookies are one big melted lump", "the cookies were totally melted when I got them"]},
        {"hard": True, "s": ["{plant} arrived dead and the pot was cracked", "Pot was broken and the {plant} was dead too"],
         "c": ["the {plant} is dead and the pot is cracked", "cracked pot and a dead {plant}, great"]},
        {"s": ["{food} was moldy by the time it got there", "There was mold all over the {food}"],
         "c": ["the {food} has mold on it", "I can't eat this, the {food} is moldy"]},
        {"s": ["Flowers were wilted and brown", "Bouquet got there all wilted after 5 days in a truck"],
         "c": ["the flowers are brown and droopy, they're dead", "the bouquet was already dead when I opened it"]},
        {"s": ["Ice packs were warm and the {food} went bad", "Cold pack had fully thawed, {food} spoiled"],
         "c": ["ice packs were warm and the {food} smells bad", "the {food} was warm and I had to throw it out"]},
        {"s": ["Steaks thawed and smelled awful", "Frozen meat got there room temperature, not safe to eat"],
         "c": ["the steaks were warm and stink", "frozen meat wasn't frozen, it was warm and gray"]},
        {"s": ["Box was late by 6 days so the {food} was rotten", "Delay killed it, {food} was spoiled on arrival"],
         "c": ["it took so long that the {food} is rotten", "by the time it came the {food} had gone off"]},
        {"s": ["Chocolates melted and leaked through the box", "Truffles turned into soup in the heat"],
         "c": ["the truffles are liquid", "all the chocolates melted together"]},
        {"s": ["{plant} froze in the mail and turned to mush", "The {plant} got frost damage and it's black now"],
         "c": ["my {plant} froze, the leaves are black", "the {plant} is mushy and dead from the cold"]},
        {"s": ["Fruit basket was rotting, juice everywhere, jar was broken too", "Peaches got there rotten and squished"],
         "c": ["the peaches are rotten", "fruit was rotten and leaking all over"]},
        {"s": ["Bread was stale and green", "Sourdough got there with green spots"],
         "c": ["the bread has green spots on it", "sourdough was green, I tossed it"]},
        {"s": ["Eggs for hatching were no good, they got cooked in the truck", "Hatching eggs overheated, none of them are viable"],
         "c": ["the hatching eggs overheated and they're all dead", "none of the eggs are good, box was hot"]},
        {"s": ["Everything was in the box but the {food} had spoiled", "Nothing missing, {food} is just spoiled"],
         "c": ["it's all here but the {food} is spoiled", "I got everything, but the {food} is bad"]},
        {"s": ["Box was in perfect shape, {food} inside was sour", "No damage on the outside, {food} had gone sour"],
         "c": ["box looks great but the {food} is sour", "the package was fine, the {food} was not, it's gone sour"]},
        {"s": ["Live worms were all dead on arrival, sat in a hot warehouse", "Live bait order got there dead"],
         "c": ["the worms are all dead", "every single one was dead when I opened the tub"]},
        {"s": ["Cake was melted and caved in, box crushed as well", "Buttercream melted all over, cake can't be eaten"],
         "c": ["the frosting melted everywhere and the cake is ruined", "birthday cake was a melted mess"]},
        {"s": ["Kimchi jar blew up from sitting in the heat, it's all spoiled", "Fermented stuff sat too long and went bad"],
         "c": ["the kimchi went bad and the lid popped", "jar was bulging and it smelled spoiled"]},
        {"s": ["Cuttings dried out completely, customer says they're not going to root", "{plant} cuttings showed up crispy and dead"],
         "c": ["the cuttings are dried up and dead", "these {plant} cuttings are crispy, no way they're alive"]},
        {"s": ["Milk soap was fine but the fresh milk was curdled", "Fresh milk curdled in transit"],
         "c": ["the milk is curdled", "milk was chunky and warm"]},
        {"s": ["Got there with ants in it and the {food} rotted", "{food} sat on a dock for a week and was crawling with bugs"],
         "c": ["there are bugs in the {food} and it's rotten", "the {food} is rotten, I had to put it straight in the trash"]},
    ],
    "not_a_claim": [
        {"hard": True, "s": ["Arrived 3 days late but everything's fine", "The {item} was late, buyer has it now and is happy"],
         "c": ["it was a few days late but it's all good", "my {item} got here late but it's fine, thanks"]},
        {"hard": True, "s": ["Box crushed but item is fine", "Box was beat up, the {frag} inside is perfect"],
         "c": ["the box was smashed but the {frag} is totally ok", "box looked awful but nothing is wrong with the {frag}"]},
        {"s": ["Customer said thanks!", "Buyer loves the {item}, left 5 stars"],
         "c": ["just got the {item} and I love it", "thank you so much, it's beautiful"]},
        {"s": ["Tracking still moving, should be there tomorrow", "The {item} was scanned this morning, on its way"],
         "c": ["looks like my {item} is out for delivery, yay", "tracking says it comes tomorrow, can't wait"]},
        {"s": ["Said never arrived but then a neighbor had it", "Buyer thought the {item} was lost, turns out it was next door"],
         "c": ["never mind, my neighbor had the {item}", "false alarm, my husband brought the package in"]},
        {"s": ["Customer wants to return the {item}, changed their mind", "Buyer doesn't want the {item} anymore, asking for a refund"],
         "c": ["I changed my mind about the {item}, can I send it back", "can I return this? I just don't need it anymore"]},
        {"s": ["I sent the wrong color, my mistake", "Mixed up two orders and mailed the wrong {item}, that's on me"],
         "c": ["you sent me the wrong color {item}", "this isn't the {item} I ordered, I think you mixed up orders"]},
        {"s": ["Hoodie doesn't fit, wants to swap for a large", "Buyer needs a different size"],
         "c": ["it's too small, can I trade it for a large", "love it but I need a bigger size"]},
        {"s": ["Thought the {small} were missing but they were under the tissue paper", "Buyer found the {small}, they were stuck in the wrapping"],
         "c": ["found the {small}, they were in the tissue the whole time, sorry", "ignore my last message, the {small} were at the bottom of the box"]},
        {"s": ["{food} was 2 days late but still cold and fresh", "Ice pack was melted but the {food} was still good"],
         "c": ["the {food} got here late but it was still cold", "ice pack had melted but the {food} was delicious"]},
        {"s": ["{plant} was a little droopy, perked right up after watering", "The {plant} lost one leaf but it's healthy"],
         "c": ["my {plant} was thirsty but it's doing great now", "a little dirt spilled but the {plant} is happy"]},
        {"s": ["Buyer gave the wrong address, it came back to me and it's in good shape", "The {item} was returned to me undeliverable, nothing wrong with it"],
         "c": ["I put in my old address, sorry, can you send it again when it gets back to you", "my fault, I typed the wrong zip, I'll pay to resend it"]},
        {"s": ["Customer asking when the {item} ships", "Haven't mailed the {item} yet, label printed only"],
         "c": ["when will my {item} ship?", "hi, has my order gone out yet"]},
        {"s": ["Color looks different than in the photos, buyer isn't thrilled", "Buyer says the {item} is smaller than expected"],
         "c": ["the {item} is smaller than I thought it would be", "the color isn't quite what I pictured"]},
        {"s": ["No packing slip in the box but the whole order was there", "Customer asked for a receipt because there wasn't one in the box"],
         "c": ["everything's here, could you email me a receipt though", "there was no invoice in the box, can you send one"]},
        {"s": ["Tape was loose and the box was open a bit, nothing missing", "Box came open but buyer checked and it's all there"],
         "c": ["the box was half open but everything is in there", "tape came off but I checked and nothing's missing"]},
        {"s": ["Only 2 days since I mailed it and the buyer is already asking", "Buyer is worried, the {item} went out yesterday"],
         "c": ["it's been two days, is my {item} coming soon?", "just checking on my {item}, I know you only mailed it yesterday"]},
        {"s": ["Was stuck for 2 weeks then delivered today, all good", "Tracking had stalled but the {item} got there this morning in one piece"],
         "c": ["it finally came! and it's in one piece", "after two weeks of no updates my {item} got here today and it's perfect"]},
        {"s": ["I accidentally sent two, buyer is mailing the extra {item} back", "Customer got an extra {item} by mistake, letting them keep it"],
         "c": ["you sent me two of the {item}, do you want one back?", "there was an extra {item} in my box, is that a gift?"]},
        {"s": ["Scratch on the {frag} was there before I shipped, it was listed as used", "Buyer noticed the chip I already described in the listing, they're ok with it"],
         "c": ["I see the little chip you mentioned in the listing, no problem", "it has the wear you described, I'm happy with it"]},
    ],
}

# Wrappers, noise and emojis are shared by every label, so they say nothing about the answer.
SELLER_OPENERS = ["", "", "Note to self: ", "Update on this one. ", "For my records: ", "Heard from the buyer. "]
FORWARDS = ['Customer wrote: "{}"', "fwd from buyer: {}", "Message from customer - {}", '"{}" - that\'s what the buyer sent me',
            "Got this in my inbox today: {}", "Hi, {}. Please let me know, thank you"]
RANT_STARTS = ["Ok so I've been selling online for six years and I still can't keep up with all this.",
               "This week has been nonstop, three markets and a sick kid.",
               "I pack every order myself at the kitchen table so I remember this one.",
               "Sorry this is long, I'm typing it on my phone.",
               "The line at the post office was out the door that day.",
               "Where do I even start.",
               "My sister usually handles this part but she's on vacation.",
               "Third message about this today.",
               "I had to look this one up twice.",
               "It's 11pm and I'm only now getting to my notes."]
RANT_ENDS = ["Anyway just writing it down so I don't forget.",
             "Buyer is a repeat customer so I want to answer today.",
             "I have like 40 other orders to get out.",
             "Not sure what else to put here.",
             "That's the whole story, I need coffee.",
             "Somebody remind me to look at this tomorrow.",
             "I'll go through my emails tonight.",
             "Going to talk to my husband about it.",
             "Typing this before I lose the sticky note.",
             "Ok back to packing."]
EMOJIS = ["😩", "🙏", "📦", "😅", "🤷", "👀", "❗"]
ABBREVIATIONS = {"package": "pkg", "received": "rcvd", "customer": "cust", "delivered": "dlvd", "tracking": "trkg",
                 "because": "bc", "please": "pls", "with": "w/", "order": "ord", "message": "msg",
                 "before": "b4", "you": "u", "are": "r"}


def make_noise():
    """An amount, shipment ID or date that has nothing to do with the label."""
    return random.choice([
        f"SHP-{random.randint(1000, 9999)}.",
        f"Order total was ${random.uniform(8, 300):.2f}.",
        f"Paid ${random.randint(4, 25)} for postage.",
        f"Mailed {random.randint(1, 12)}/{random.randint(1, 28)}.",
        f"Order #{random.randint(10000, 99999)}, ${random.randint(10, 250)}.",
    ])


def add_typo(text):
    """Swaps or drops a letter inside one longer word. Never touches IDs, amounts or dates."""
    words = text.split(" ")
    spots = [i for i, w in enumerate(words) if w.isalpha() and len(w) >= 5]
    if not spots:
        return text
    i = random.choice(spots)
    w, j = words[i], random.randint(1, len(words[i]) - 3)
    words[i] = random.choice([w[:j] + w[j + 1] + w[j] + w[j + 2:], w[:j] + w[j + 1:]])
    return " ".join(words)


def abbreviate(text):
    return re.sub(r"\b[A-Za-z]+\b",
                  lambda m: ABBREVIATIONS.get(m[0].lower(), m[0]) if random.random() < 0.7 else m[0], text)


def make_messy(text):
    if random.random() < 0.35:
        text = abbreviate(text)
    for _ in range(random.choice([0, 0, 1, 2])):
        text = add_typo(text)
    if random.random() < 0.25:                     # run-on: join the sentences
        text = re.sub(r"[.!] +(?=\S)", lambda m: random.choice([" and ", " so ", ", ", " "]), text)
    if random.random() < 0.4:
        text = text.lower()
    if random.random() < 0.2:
        text = f"{text} {random.choice(EMOJIS)}"
    return text


def make_note(wording, voice):
    core = wording.format(**{slot: random.choice(options) for slot, options in SLOTS.items()})
    core = core[0].upper() + core[1:] if voice != "customer" else core
    if voice == "seller":
        text = f"{random.choice(SELLER_OPENERS)}{core}."
    elif voice == "customer":
        text = random.choice(FORWARDS).format(core)
    elif voice == "short":
        text = core
    else:
        text = f"{random.choice(RANT_STARTS)} {core}. {random.choice(RANT_ENDS)}"
    if random.random() < 0.35:
        noise = make_noise()
        text = f"{noise} {text}" if random.random() < 0.5 else f"{text.rstrip('.')}. {noise}"
    return make_messy(text)


def build_notes():
    """Returns (train, val), each a shuffled list of {"text", "label"}. Same output every run."""
    random.seed(42)
    train, val, seen = [], [], set()
    for label in LABELS:
        can_be_val = [i for i, s in enumerate(SCENARIOS[label]) if not s.get("hard")]
        val_ids = random.sample(can_be_val, VAL_SCENARIOS)
        for i, scenario in enumerate(SCENARIOS[label]):
            wordings = {"s": cycle(scenario["s"]), "c": cycle(scenario["c"])}   # take turns, so all are used
            for voice in VOICES:
                wording = next(wordings["c" if voice == "customer" else "s"])
                text = make_note(wording, voice)
                while text.lower() in seen:
                    text = make_note(wording, voice)
                seen.add(text.lower())
                (val if i in val_ids else train).append({"text": text, "label": label})
    random.shuffle(train)
    random.shuffle(val)
    return train, val


def save_notes(path, notes):
    with open(path, "w", encoding="utf-8") as f:
        for note in notes:
            f.write(json.dumps(note, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    train, val = build_notes()
    save_notes(TRAIN_FILE, train)
    save_notes(VAL_FILE, val)
    print(f"wrote {len(train)} train and {len(val)} val notes")
