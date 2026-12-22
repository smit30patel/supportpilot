"""The 40 help-center articles for Acme Outdoor Gear.

Policy numbers (window, fees, prices) come from app/acme/policy.py, so the help center always
says the same thing the API enforces. Written out by generate_acme.py.
"""

from app.acme import policy as p


def usd(cents: int) -> str:
    return f"${cents // 100}" if cents % 100 == 0 else f"${cents / 100:.2f}"


WINDOW = p.RETURN_WINDOW_DAYS
LABEL_FEE = usd(p.RETURN_LABEL_FEE_CENTS)
FREE_OVER = usd(p.FREE_SHIPPING_OVER_CENTS)
STANDARD = usd(p.STANDARD_SHIPPING_CENTS)
EXPEDITED = usd(p.EXPEDITED_SHIPPING_CENTS)
OVERNIGHT = usd(p.OVERNIGHT_SHIPPING_CENTS)
WARRANTY = f"{p.WARRANTY_YEARS} year" if p.WARRANTY_YEARS == 1 else f"{p.WARRANTY_YEARS} years"

# slug -> (title, markdown body)
ARTICLES: dict[str, tuple[str, str]] = {
    # ---------------------------------------------------------------- Shipping
    "shipping-options-and-costs": (
        "Shipping options and costs",
        f"""
We ship from our warehouse in Denver, Colorado to all 50 US states.

| Method | Cost | Delivery after shipping |
|---|---|---|
| Standard | {STANDARD}, free on orders over {FREE_OVER} | 3 to 5 business days |
| Expedited | {EXPEDITED} | 2 business days |
| Overnight | {OVERNIGHT} | Next business day |

The free shipping threshold is based on your item total after discounts and before tax. It applies to Standard shipping only. Gift cards are delivered by email and never have a shipping charge.
""",
    ),
    "delivery-times": (
        "How long delivery takes",
        """
Total delivery time is processing time plus shipping time.

- **Processing:** most orders leave our warehouse within 1 business day.
- **Shipping:** Standard takes 3 to 5 business days, Expedited takes 2 business days, and Overnight arrives the next business day.

Business days are Monday to Friday, not counting US federal holidays. An order placed on Friday evening is normally packed on Monday.

During our busiest weeks, from late November through December, processing can take up to 3 business days. The estimated delivery date on your order already includes this.
""",
    ),
    "order-processing-and-cutoff-times": (
        "Order processing and cutoff times",
        """
Orders placed before 1 pm Mountain Time on a business day are usually packed the same day. Orders placed later are packed the next business day.

For Overnight shipping, the 1 pm Mountain Time cutoff is strict. An Overnight order placed at 2 pm on Tuesday ships Wednesday and arrives Thursday.

We don't pack or ship orders on weekends or US federal holidays.
""",
    ),
    "tracking-your-order": (
        "Tracking your order",
        """
We email a tracking number as soon as your order ships. Our carrier is TrailPost, and tracking numbers start with "TP".

Tracking can take up to 24 hours to show its first scan. If your order still says "processing", it hasn't left the warehouse and has no tracking number yet.

You can also ask our support assistant. Give it the email address on the order, plus the order number if you have it. Order numbers look like AOG-10001 and are in your confirmation email.
""",
    ),
    "late-or-missing-packages": (
        "Late or missing packages",
        """
**Running late:** if your package is more than 3 business days past its estimated delivery date, contact us and we'll open a trace with the carrier. A trace takes up to 5 business days.

**Marked delivered but not there:** check with neighbors and around your door first. Carriers sometimes mark a package delivered a few hours early. If it hasn't turned up after 24 hours, contact us within 14 days of the delivery date.

If the package is confirmed lost, we'll send a replacement or give you a full refund, whichever you prefer. A member of our team handles every lost package personally.
""",
    ),
    "international-shipping": (
        "International shipping",
        """
We ship to Canada, the United Kingdom, the European Union and Australia.

| Destination | Cost | Delivery time |
|---|---|---|
| Canada | $14.95 | 6 to 10 business days |
| UK and EU | $24.95 | 8 to 14 business days |
| Australia | $24.95 | 8 to 14 business days |

Free shipping, Expedited and Overnight are not available for international orders. Camp fuel can't be shipped outside the United States. We don't ship to any other countries at the moment.
""",
    ),
    "duties-and-import-taxes": (
        "Duties and import taxes",
        """
International orders may be charged duties, import taxes or a customs handling fee by the destination country. These are not included in our prices or shipping costs, and the customer pays them on delivery.

We can't predict the exact amount because each country sets its own rules. Your local customs office can give you an estimate.

If you refuse a package because of import charges, we'll refund the items once they come back to us, minus the original shipping cost.
""",
    ),
    "po-boxes-alaska-hawaii-military": (
        "PO boxes, Alaska, Hawaii and military addresses",
        """
**PO boxes:** we deliver to PO boxes with Standard shipping only.

**Alaska and Hawaii:** Standard shipping costs the same as for the rest of the US but takes 5 to 9 business days. Expedited takes 3 to 4 business days. Overnight isn't available.

**APO, FPO and DPO addresses:** Standard shipping only. Allow 10 to 20 business days.

Camp fuel travels by ground, so it can't be sent to Alaska, Hawaii, PO boxes or military addresses.
""",
    ),
    # ---------------------------------------------------------------- Returns
    "return-policy": (
        "Return policy",
        f"""
You can return most items within **{WINDOW} days of delivery** for a refund to your original payment method.

To qualify, an item must be:

- Unworn and unwashed, with the original tags attached
- Delivered no more than {WINDOW} days ago
- Not marked as final sale
- Not camp fuel or a gift card

The {WINDOW} days start on the day your order was delivered, not the day you ordered it. We can't make exceptions to the {WINDOW}-day window.

A return label costs {LABEL_FEE}, which we take off your refund. If something is wrong with your item, see our warranty instead. Defects are covered for {WARRANTY}, even on final-sale items.
""",
    ),
    "how-to-start-a-return": (
        "How to start a return",
        f"""
1. Ask our support assistant to start a return. Have the email address on the order ready, plus the order number if you can find it.
2. Tell us which item you're returning and why.
3. We'll email you a prepaid label.
4. Pack the item with its tags attached and drop it off at any TrailPost location within 14 days.

You can return part of an order. Each item gets its own return number, starting with "RMA". The {LABEL_FEE} label fee applies to each return.

An order has to be delivered before you can start a return.
""",
    ),
    "final-sale-items": (
        "Final-sale items",
        f"""
Items marked **final sale** can't be returned or exchanged, even within {WINDOW} days and even if they're unworn. Final-sale items are deeply discounted, usually 40% off, and are clearly marked on the product page, in the cart and in your confirmation email.

The same product can be final sale in one order and regular price in another. What counts is how it was sold to you.

Final-sale items are still covered by our {WARRANTY} warranty against defects. We also replace a final-sale item if we sent the wrong one or it arrived damaged.
""",
    ),
    "items-that-cannot-be-returned": (
        "Items that can't be returned",
        f"""
We can't accept returns of:

- **Final-sale items**
- **Camp fuel**, because it's a hazardous material and can't go through the mail
- **Gift cards**
- Items that have been worn, washed or used outdoors
- Items delivered more than {WINDOW} days ago

If an item is defective, the return rules don't apply. See our warranty article instead.
""",
    ),
    "condition-of-returned-items": (
        "What condition returned items must be in",
        """
Returned items must be unworn and unwashed, with the original tags attached.

Trying things on at home is fine. Please try footwear on a clean indoor floor, because boots with dirt or wear on the soles can't be accepted. Tents, sleeping bags and stoves must be unused. It's fine to set up a tent once indoors to check it.

We inspect every return. If an item doesn't meet these conditions, we send it back to you and don't issue a refund.
""",
    ),
    "when-you-will-get-your-refund": (
        "When you'll get your refund",
        f"""
We refund your original payment method within **{p.REFUND_BUSINESS_DAYS} business days** of receiving your return. We'll email you when it's done. Your bank may take a few more days to show it.

Your refund is the price you paid for the item, minus the {LABEL_FEE} return label. Original shipping charges are refunded only if we made a mistake, such as sending the wrong item.

If you paid with a gift card, the refund goes back to a new gift card.
""",
    ),
    "return-shipping-cost": (
        "What a return costs",
        f"""
A prepaid return label costs {LABEL_FEE}. We take it off your refund, so there's nothing to pay up front.

The label is free when:

- We sent the wrong item
- The item arrived damaged
- You're sending an item in for a warranty claim
- You're exchanging for a different size or color

Please use our label. We can't refund postage you buy yourself.
""",
    ),
    "returning-a-gift": (
        "Returning a gift",
        f"""
You can return a gift if it was delivered within the last {WINDOW} days and meets our normal return conditions. You'll need the order number, which is on the packing slip.

Gift returns are refunded as an Acme gift card, not cash, and we won't tell the person who bought it. Because the order is under someone else's email address, our support team handles gift returns directly. Ask the assistant to connect you with a person.
""",
    ),
    "international-returns": (
        "Returns from outside the US",
        f"""
International orders have the same {WINDOW}-day window and the same conditions as US orders.

We can't provide prepaid labels outside the US, so you'll need to arrange and pay for return postage yourself. The {LABEL_FEE} label fee doesn't apply. We recommend a tracked service, because we can't refund packages that never reach us.

Duties and import taxes aren't refundable by Acme. Your customs office may refund them if you show proof of return.
""",
    ),
    # ---------------------------------------------------------------- Exchanges
    "exchanges": (
        "Exchanging an item",
        f"""
You can exchange an item for a different size or color of the same product within {WINDOW} days of delivery. The usual return conditions apply, and final-sale items can't be exchanged.

Exchanges are free: we cover the return label and Standard shipping on the replacement. A person on our support team sets up each exchange so they can check stock and hold the new size for you.

Want a different product altogether? Return the original for a refund and place a new order.
""",
    ),
    "wrong-or-damaged-item": (
        "We sent the wrong item or it arrived damaged",
        """
We're sorry. Contact us within 14 days of delivery and we'll put it right at no cost to you.

Please send:

- Your order number
- A photo of the item, and of the box if it was damaged in transit

We'll send a replacement with Expedited shipping, or a full refund including original shipping if you prefer. This applies to final-sale items too. A person on our support team handles these cases.
""",
    ),
    # ---------------------------------------------------------------- Warranty
    "warranty-coverage": (
        "What our warranty covers",
        f"""
Every Acme product has a **{WARRANTY} warranty against defects** in materials and workmanship. It starts on the delivery date.

Examples of what's covered:

- Seams that come apart
- Zippers or buckles that fail in normal use
- Waterproof fabric that delaminates
- Boot soles that separate
- Headlamps or stoves that stop working

If your item has a covered defect, we'll repair it, replace it or, if neither is possible, refund it. The warranty applies to final-sale items as well. It covers the original buyer and can't be transferred.
""",
    ),
    "what-the-warranty-does-not-cover": (
        "What the warranty doesn't cover",
        f"""
Our {WARRANTY} warranty is for defects only. It doesn't cover:

- Normal wear and tear, such as worn-down soles or faded fabric
- Accidents, cuts, burns and tears
- Damage from improper washing or storage
- Items that were altered or repaired by someone else
- Sizing or fit, or a change of mind
- Loss or theft
- Camp fuel and gift cards

If your item is damaged but not covered, our repair service may still be able to help.
""",
    ),
    "making-a-warranty-claim": (
        "How to make a warranty claim",
        """
1. Tell our support assistant you have a warranty claim, and it will connect you with a person. Our team reviews every claim by hand.
2. Send your order number, a short description of the problem and 2 or 3 clear photos.
3. We'll reply within 2 business days. If we need to see the item, we'll send a free shipping label.
4. Approved repairs take about 3 weeks. Approved replacements ship within 2 business days.

Please clean the item before sending it in. We can't inspect gear that's dirty or wet.
""",
    ),
    "repairs-outside-warranty": (
        "Repairs outside the warranty",
        """
Tore your jacket on a branch? We can fix many things the warranty doesn't cover.

| Repair | Price |
|---|---|
| Patch a tear up to 4 inches | $25 |
| Replace a zipper | $45 |
| Replace a buckle or strap | $15 |
| Reseal jacket seams | $35 |

Repairs take 2 to 3 weeks, and return shipping is included. We don't repair footwear or sleeping pads. Contact our support team with a photo to get started.
""",
    ),
    # ---------------------------------------------------------------- Sizing
    "summit-jacket-sizing": (
        "Sizing guide: Summit jackets",
        """
This chart covers the Summit Rain Jacket, Down Jacket, Fleece, Wind Shell and Insulated Vest. All measurements are of your body, in inches.

| Size | Chest | Waist | Sleeve |
|---|---|---|---|
| XS | 32 to 34 | 26 to 28 | 31 |
| S | 35 to 37 | 29 to 31 | 32 |
| M | 38 to 40 | 32 to 34 | 33 |
| L | 41 to 43 | 35 to 37 | 34 |
| XL | 44 to 47 | 38 to 41 | 35 |

The Rain Jacket and Wind Shell are cut with room for a fleece underneath, so take your normal size. The Down Jacket and Fleece fit closer to the body. Size up if you plan to wear thick layers under them.
""",
    ),
    "trailhead-footwear-sizing": (
        "Sizing guide: Trailhead footwear",
        """
Trailhead footwear comes in US unisex sizes 7 to 12, in whole sizes only.

| US | EU | Foot length |
|---|---|---|
| 7 | 40 | 9.6 in |
| 8 | 41 | 9.9 in |
| 9 | 42 | 10.25 in |
| 10 | 43 | 10.6 in |
| 11 | 44 | 10.9 in |
| 12 | 45 | 11.25 in |

- **Mid Hiking Boots and Low Hiking Shoes:** true to size. If you wear a half size, go up.
- **Winter Boots:** go up one full size to leave room for thick socks. If you wear a half size, round up first, so a 9.5 becomes an 11.
- **Trail Runners:** snug by design. Go up one size if you have wide feet.
- **Camp Sandals:** if you wear a half size, go down.
""",
    ),
    "ridgeline-pack-sizing": (
        "Sizing guide: Ridgeline packs",
        """
Pack fit depends on the length of your torso, not your height. To measure it, tilt your head forward and find the bony bump at the base of your neck. Measure from there down to the level of the top of your hip bones.

| Size | Torso length |
|---|---|
| S/M | 15 to 18 inches |
| M/L | 18 to 21 inches |

The Ridgeline 38, 55 and 70 come in both sizes. The 22 Daypack and the Hip Pack come in one size. At exactly 18 inches, choose S/M for the 38 and M/L for the 55 and 70.

**Which volume?** 22 liters suits day hikes, 38 suits one or two nights, 55 suits three to five nights, and 70 suits a week or winter trips.
""",
    ),
    "how-to-measure-yourself": (
        "How to measure yourself",
        """
Use a soft tape measure over light clothing.

- **Chest:** around the fullest part, with the tape level under your arms
- **Waist:** around your natural waistline, just above your belly button
- **Sleeve:** from the center of the back of your neck, over the shoulder, to your wrist
- **Foot:** stand on a sheet of paper, mark your heel and longest toe, and measure between them. Do both feet and use the longer one.

Then compare your numbers with the sizing guide for the product you want.
""",
    ),
    "between-sizes": (
        "What to do if you're between sizes",
        f"""
For jackets, go up if you'll wear layers underneath and down if you want a closer fit. For footwear, most people should go up, because feet swell on long hikes.

Not sure? Order one size, and if it doesn't fit, exchange it free within {WINDOW} days of delivery. Keep the tags on and try footwear indoors. Final-sale items can't be exchanged, so check the sizing guide carefully before you buy one.
""",
    ),
    # ---------------------------------------------------------------- Payment
    "payment-methods": (
        "Payment methods we accept",
        """
We accept:

- Visa, Mastercard, American Express and Discover
- PayPal
- Apple Pay and Google Pay
- Acme gift cards

We don't accept checks, cash on delivery, cryptocurrency or installment plans. All prices are in US dollars. Your card is charged when you place the order.

We'll never ask for your full card number by chat or email.
""",
    ),
    "gift-cards": (
        "Gift cards",
        """
Acme gift cards are sent by email, usually within an hour, in amounts from $25 to $500. They never expire and have no fees.

To use one, enter the code at checkout. You can combine a gift card with one other payment method, and any balance stays on the card for next time.

Gift cards can't be returned, exchanged for cash or used to buy other gift cards. If you've lost yours, contact us with the order number and we'll resend the code.
""",
    ),
    "promo-codes-and-discounts": (
        "Promo codes and discounts",
        """
Enter your promo code at checkout. You can use one code per order. Codes don't apply to gift cards or final-sale items, and we can't add a code after an order is placed.

New customers get 10% off their first order when they sign up for our newsletter. Students, teachers, military members and first responders get 15% off with a code we send after verifying their status on our website.
""",
    ),
    "price-adjustments": (
        "Price adjustments",
        """
If the price of something you bought drops within 14 days of your order date, we'll refund the difference once. Contact our support team with your order number.

Price adjustments don't apply when the lower price is a final-sale markdown, comes from a promo code, or is for a different size or color. We don't match other stores' prices.
""",
    ),
    "sales-tax-and-declined-payments": (
        "Sales tax and declined payments",
        """
**Sales tax:** we charge sales tax where the law requires it, based on your shipping address. The exact amount is shown at checkout before you pay. When you return an item, we refund the tax on it too.

**Declined payments:** check that your billing address matches what your bank has on file, and that the card hasn't expired. If it still fails, contact your bank, as we can't see why a payment was declined. A declined order may show as pending for a few days. That is a temporary hold and will drop off on its own.
""",
    ),
    # ---------------------------------------------------------------- Orders
    "cancelling-an-order": (
        "Cancelling an order",
        f"""
You can cancel an order while its status is still **processing**. Orders are often packed within a few hours, so contact us as soon as you can. A person on our support team has to make the change. We'll refund you in full within 3 business days.

Once an order has shipped, we can't cancel it or call it back. You can return the items for a refund within {WINDOW} days of delivery, unless they're final sale.
""",
    ),
    "changing-an-order": (
        "Changing an order or its address",
        """
We can change the shipping address, size or color while an order is still **processing**. Contact our support team right away, because a person has to make the change.

We can't add items to an order that's already placed. Please place a second order instead.

After an order ships, we can't change the address. You may be able to redirect the package on the TrailPost website with your tracking number.
""",
    ),
    "what-order-statuses-mean": (
        "What your order status means",
        """
- **Processing:** we have your order and are getting it ready. You can still ask us to change or cancel it.
- **Shipped:** your order is with the carrier and has a tracking number. It can no longer be changed.
- **Delivered:** the carrier has marked it as delivered. Your return window starts on this day.
- **Cancelled:** the order was cancelled and the payment refunded.

All the items in an order ship together in one package.
""",
    ),
    "out-of-stock-items": (
        "Out-of-stock items",
        """
Popular sizes sell out, especially in fall. Choose "Email me" on the product page and we'll let you know when your size is back. Most items restock within 4 to 6 weeks.

We don't take backorders or hold items, and we can't promise a restock date. Final-sale products don't come back once they're gone.
""",
    ),
    # ---------------------------------------------------------------- Contact, account, care
    "contact-hours": (
        "How to contact us",
        """
Our support assistant is available 24 hours a day. When you need a person, our three-person support team is here:

- **Monday to Friday:** 8 am to 6 pm Mountain Time
- **Saturday:** 9 am to 3 pm Mountain Time
- **Sunday and US federal holidays:** closed

Email support@acmeoutdoor.example or call (303) 555-0142. We answer emails within 1 business day. You can also ask the assistant to pass your conversation to our team.
""",
    ),
    "keeping-your-order-information-safe": (
        "Keeping your order information safe",
        """
To protect your privacy, we only share order details when the email address you give us matches the one on the order. An order number alone isn't enough, and we can't look up orders for friends or family.

Our support assistant will never ask for your password or full card number. If you get a message that does, don't reply. Forward it to support@acmeoutdoor.example.

If you no longer have access to the email address on your order, our support team can help you another way.
""",
    ),
    "caring-for-your-gear": (
        "Caring for your gear",
        """
- **Rain jackets and shells:** machine wash cold with a technical cleaner and tumble dry low. Heat helps restore the water-repellent finish. Don't use fabric softener.
- **Down jackets and sleeping bags:** wash on a gentle cycle with down soap. Tumble dry low with clean tennis balls until completely dry.
- **Boots:** brush off dirt, take out the insoles and air dry. Never dry them by a fire or heater, because it weakens the glue.
- **Tents:** always dry them fully before storage. Don't machine wash.
- **Packs:** hand wash with mild soap and hang to dry.

Damage from improper washing or drying isn't covered by the warranty.
""",
    ),
}
