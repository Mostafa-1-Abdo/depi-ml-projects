/* OptiMile presentation-only localization. Backend identifiers, CSV/JSON,
   numbers and clock times retain their canonical values in either language. */
(() => {
  "use strict";
  const entries = `
OptiMile | Dispatch Intelligence|OptiMile — إدارة التوصيل
OptiMile home|الصفحة الرئيسية لـ OptiMile
Main navigation|القائمة الرئيسية
Plan|التخطيط
Saved routes|المسارات المحفوظة
Help|مساعدة
Toggle appearance|تغيير المظهر
Toggle light and dark appearance|التبديل بين الوضع الفاتح والداكن
Switch to light mode|التبديل إلى الوضع الفاتح
Switch to dark mode|التبديل إلى الوضع الداكن
Plan deliveries|تخطيط عمليات التوصيل
Choose stops and prepare your fleet.|اختر نقاط التوصيل وجهّز أسطولك.
Public demo · use fictional stops only. Do not enter customer addresses.|نسخة تجريبية عامة · استخدم نقاطًا افتراضية فقط، ولا تُدخل عناوين العملاء.
Ready to plan|جاهز للتخطيط
Delivery source|مصدر بيانات التوصيل
Demo|مثال تجريبي
Import CSV|استيراد CSV
On map|على الخريطة
Delivery route|مسار التوصيل
Loading routes…|جارٍ تحميل المسارات…
Delivery stops CSV|ملف CSV لنقاط التوصيل
Try sample CSV|جرّب ملف CSV نموذجيًا
Up to 100 stops|حتى 100 نقطة
Depot latitude|خط عرض المستودع
Depot longitude|خط طول المستودع
Departure date|تاريخ الانطلاق
Departure time|وقت الانطلاق
Use delivery locations inside central Cairo.|استخدم مواقع توصيل داخل وسط القاهرة.
Add delivery locations|إضافة مواقع التوصيل
Place a depot, then click streets to add delivery stops.|حدّد المستودع، ثم اضغط على الشوارع لإضافة نقاط التوصيل.
No depot or stops yet|لم تُحدد نقطة مستودع أو توصيل بعد
Place depot|تحديد المستودع
Add stop|إضافة نقطة
Fleet|الأسطول
Decrease vehicle count|تقليل عدد المركبات
Vehicle count|عدد المركبات
Increase vehicle count|زيادة عدد المركبات
Vehicle capacity|سعة المركبة
Capacity / vehicle (litres)|السعة لكل مركبة (لتر)
Automatic|تلقائية
Leave blank to estimate capacity automatically from parcel volumes.|اترك الحقل فارغًا لتقدير السعة تلقائيًا من أحجام الطرود.
Different vehicle capacities|سعات مختلفة للمركبات
Enforce delivery time windows|الالتزام بالنوافذ الزمنية للتوصيل
On: start service in window; wait if early.|مفعّل: يبدأ التسليم داخل النافذة؛ الانتظار مسموح.
Off: arrival estimates only.|غير مفعّل: تقديرات الوصول فقط.
Optimize routes|تحسين المسارات
Dispatch controls|أدوات إدارة التوصيل
Simulation in progress|المحاكاة قيد التشغيل
Advance a vehicle to its next stop, then replan from its latest checkpoint. No GPS tracking.|انقل المركبة إلى نقطة التوصيل التالية، ثم أعد التخطيط من آخر نقطة وصلت إليها. لا يوجد تتبع GPS.
Vehicle|المركبة
Complete next stop|إكمال النقطة التالية
Manage orders|إدارة الطلبات
Pick delivery location|تحديد موقع التوصيل
Click a street on the map to place a new delivery.|اضغط على شارع بالخريطة لإضافة نقطة توصيل جديدة.
Parcels|الطرود
Total litres|الحجم الإجمالي (لتر)
Optional parcel & delivery details|تفاصيل اختيارية للطرود والتوصيل
Largest parcel (L)|حجم أكبر طرد (لتر)
Estimated from parcel count|يُقدّر من عدد الطرود
If blank, assumes equal-sized parcels.|عند ترك الحقل فارغًا، يُفترض تساوي أحجام الطرود.
Service after|بدء التسليم بعد
Service before|بدء التسليم قبل
Optional service-start window on the departure date.|نافذة زمنية اختيارية لبدء التسليم في تاريخ الانطلاق.
New parcels must be available on the selected vehicle.|يجب أن تكون الطرود الجديدة موجودة في المركبة المختارة.
Add delivery|إضافة طلب توصيل
Cancel delivery|إلغاء طلب توصيل
Map number · delivery ID. Select to locate it on the map.|رقم الخريطة · معرّف التوصيل. اختره لتحديد موقعه على الخريطة.
Cancelled parcels still occupy vehicle capacity in this pilot.|تظل الطرود الملغاة تشغل جزءًا من سعة المركبة في هذه النسخة التجريبية.
Traffic conditions|حالة المرور
Live traffic|حركة المرور المباشرة
Auto-refresh every 10 minutes while this dispatch is open|تحديث تلقائي كل 10 دقائق أثناء فتح عملية التوصيل
Live source not configured.|لم يُضبط مصدر بيانات المرور المباشرة.
Refresh now|تحديث الآن
Test simulated congestion|اختبار الازدحام الافتراضي
For testing only. Switches off live traffic and slows a chosen area artificially.|للاختبار فقط. يوقف بيانات المرور المباشرة ويبطئ الحركة في منطقة مختارة افتراضيًا.
Choose congestion area on map|اختر منطقة الازدحام على الخريطة
No area selected|لم تُحدد منطقة
Test area radius (m)|نصف قطر منطقة الاختبار (متر)
Travel time|زمن القيادة
Run congestion test|تشغيل اختبار الازدحام
Reset congestion test|إعادة ضبط اختبار الازدحام
Return to planner|العودة إلى التخطيط
Preparing delivery locations…|جارٍ تجهيز مواقع التوصيل…
Interactive dispatch map|خريطة التوصيل التفاعلية
Map style|نوع الخريطة
Street|الشوارع
Offline|دون إنترنت
Online|متصل بالإنترنت
Fit route|إظهار المسار بالكامل
Fit|ملاءمة
Full screen|ملء الشاشة
Expand map|تكبير الخريطة
Exit full screen|الخروج من ملء الشاشة
Your delivery points will appear here|ستظهر نقاط التوصيل هنا
◆ Depot|◆ المستودع
● Stop|● نقطة توصيل
Central Cairo routing area|منطقة تخطيط المسارات بوسط القاهرة
Remove routes and retain delivery points|إزالة المسارات والإبقاء على نقاط التوصيل
Reset routes|إعادة ضبط المسارات
Replay route drawing|إعادة عرض رسم المسارات
↻ Replay|↻ إعادة العرض
Select your deliveries|اختر نقاط التوصيل
Dispatch results|نتائج التخطيط
Sum of vehicle duty time, including driving, service and waiting|مجموع أوقات عمل المركبات، بما في ذلك القيادة والتسليم والانتظار
Total duration|إجمالي المدة
Total drive|إجمالي القيادة
Total service|إجمالي التسليم
Clock time when the last vehicle finishes|الوقت الذي تنتهي فيه آخر مركبة
Expected finish|الانتهاء المتوقع
Stops|النقاط
Vehicles|المركبات
Central Cairo · Simulation estimates · Static roads|وسط القاهرة · تقديرات المحاكاة · شبكة طرق ثابتة
Start dispatch|بدء التوصيل
Delivery schedule|جدول التوصيل
Dispatch progress|تقدّم التوصيل
Waiting for dispatch|في انتظار بدء التوصيل
Refresh status|تحديث الحالة
Order|الترتيب
Stop|نقطة التوصيل
ETA|الوصول المتوقع
Service|التسليم
Window|النافذة الزمنية
Status|الحالة
Delivery details|تفاصيل التوصيل
Click streets to add delivery locations, drag pins to move them, then change parcel quantities and optional time windows.|اضغط على الشوارع لإضافة مواقع التوصيل، واسحب العلامات لتغيير مواقعها، ثم عدّل كميات الطرود والنوافذ الزمنية الاختيارية.
Edit points on map|تعديل النقاط على الخريطة
Clear draft|مسح المسودة
No delivery stops added yet. Place the depot first, then choose Add stop on the map.|لم تُضف نقاط توصيل بعد. حدّد المستودع أولًا، ثم اختر «إضافة نقطة» على الخريطة.
Latitude|خط العرض
Longitude|خط الطول
Total L|إجمالي اللترات
Largest L|حجم الأكبر (لتر)
Window opens|بداية النافذة
Window closes|نهاية النافذة
Delivery windows use local clock time on the departure date. The example volume defaults are editable assumptions. Routing is restricted to the outlined central Cairo area.|تستخدم نوافذ التوصيل التوقيت المحلي في تاريخ الانطلاق. أحجام الطرود الافتراضية مجرد افتراضات قابلة للتعديل. يقتصر تخطيط المسار على منطقة وسط القاهرة المحدّدة.
Save dispatch|حفظ خطة التوصيل
Export CSV|تصدير CSV
Export JSON|تصدير JSON
Select and optimize a route to inspect stop order and estimated duration.|اختر مسارًا وحسّنه لعرض ترتيب النقاط والمدة المقدّرة.
Schedule breakdown|تفصيل الجدول الزمني
Compare the optimized route against the simulated reference driver|قارن المسار المحسّن بمسار السائق المرجعي الافتراضي
Compare simulated driver|مقارنة بالسائق الافتراضي
Estimate operating time cost|تقدير تكلفة وقت التشغيل
Cost per vehicle hour (EGP)|تكلفة ساعة عمل المركبة (جنيه مصري)
Enter your own rate|أدخل التكلفة التي تناسبك
ESTIMATED TIME COST|التكلفة الزمنية المقدّرة
Based on estimated vehicle duty time only. Excludes fuel, tolls, fixed costs and real-world validation.|يعتمد فقط على التقدير الزمني لعمل المركبة. لا يشمل الوقود أو الرسوم أو التكاليف الثابتة، ولم يُتحقق منه ميدانيًا.
All vehicles|جميع المركبات
Find stop|البحث عن نقطة
Stop ID|معرّف النقطة
Search stop ID|البحث بمعرّف نقطة التوصيل
Packages|الطرود
Saved dispatches|خطط التوصيل المحفوظة
Save a completed plan to reopen it in this browser. Nothing is uploaded.|احفظ الخطة المكتملة لإعادة فتحها في هذا المتصفح. لا يتم رفع أي بيانات.
No saved dispatches yet.|لا توجد خطط توصيل محفوظة بعد.
Workspace guide|دليل الاستخدام
1. Choose your deliveries|1. اختر نقاط التوصيل
Select a demo dispatch, import a delivery CSV, or place stops directly on the map in the supported Cairo area.|اختر خطة تجريبية، أو استورد ملف CSV للتوصيل، أو أضف النقاط مباشرة على الخريطة داخل منطقة القاهرة المدعومة.
2. Plan the dispatch|2. خطّط للتوصيل
Choose vehicle count, capacity and delivery windows. Optimize to assign stops and estimate arrival times.|حدّد عدد المركبات وسعتها ونوافذ التوصيل الزمنية. حسّن المسارات لتوزيع النقاط وتقدير أوقات الوصول.
3. Review and share|3. راجع وشارك
Inspect numbered stops on the map, filter the vehicle manifest, and export your plan.|استعرض نقاط التوصيل المرقمة على الخريطة، وصفِّ كشف المركبات، وصدّر خطتك.
This local pilot uses simulated delivery data and static road estimates. Street tiles require internet and show road names, not live congestion. Browse anywhere with Street; the outlined central Cairo area is the supported routing region. The Offline layer shows only bundled Cairo streets and sends no viewport requests. CSV records remain local; Street requests map tiles for the visible viewport. Reset routes keeps your selected stops and fleet settings. Start dispatch opens a checkpoint-based simulation. Complete stops, add or cancel orders and simulate congestion to replan the remaining deliveries. Optional live traffic uses sparse road probes only when explicitly refreshed. No actual driver tracking or field validation is implied.|تستخدم هذه النسخة التجريبية بيانات توصيل افتراضية وتقديرات لشبكة طرق ثابتة. تتطلب خريطة الشوارع الإنترنت وتعرض أسماء الطرق لا الازدحام المباشر. يمكنك تصفح أي مكان بخريطة الشوارع، لكن منطقة التخطيط المدعومة هي وسط القاهرة الموضحة على الخريطة. تعرض خريطة دون إنترنت شوارع القاهرة المضمّنة فقط دون إرسال طلبات للمنطقة المعروضة. تبقى سجلات CSV محليًا؛ وتطلب خريطة الشوارع مربعات المنطقة المعروضة. تحافظ إعادة ضبط المسارات على النقاط المحددة وإعدادات الأسطول. يبدأ التوصيل محاكاة قائمة على نقاط التوقف. أكمل النقاط أو أضف وألغِ الطلبات واختبر الازدحام لإعادة تخطيط التوصيلات المتبقية. تستخدم حركة المرور المباشرة الاختيارية قياسات محدودة للطرق عند تحديثها. لا يوجد تتبع فعلي للسائقين أو تحقق ميداني.
This saves the estimated route, stops and timetable in your current browser, even after closing the page. Only save records on a device you trust.|يحفظ هذا المسار المقدّر ونقاطه وجدوله الزمني داخل المتصفح الحالي، حتى بعد إغلاق الصفحة. احفظ السجلات على جهاز تثق به فقط.
Dispatch name|اسم خطة التوصيل
Morning Cairo dispatch|جولة توصيل صباحية بالقاهرة
Cancel|إلغاء
Save locally|حفظ محليًا
No window|لا توجد نافذة
Late estimate|تأخير متوقع
On schedule|ضمن الموعد
Not evaluated|غير مُقيّم
EST. COMPLETION|المدة المقدّرة للانتهاء
TOTAL SERVICE|إجمالي التسليم
TOTAL WAITING|إجمالي الانتظار
LATE STOPS (EST.)|النقاط المتأخرة (تقدير)
Routes ready|المسارات جاهزة
Review dispatch|راجع خطة التوصيل
No feasible plan found. Try more capacity or disable hard windows.|تعذّر العثور على خطة ممكنة. جرّب زيادة السعة أو إلغاء القيود الإلزامية للنوافذ الزمنية.
No feasible plan found|تعذّر العثور على خطة ممكنة
Dispatch optimized.|تم تحسين خطة التوصيل.
Custom local input — no reference score.|بيانات محلية مخصّصة، دون نتيجة مرجعية للمقارنة.
Fleet drive time is the sum across vehicles.|زمن قيادة الأسطول هو مجموع أزمنة قيادة جميع المركبات.
Arrival estimates are diagnostic; delivery windows were not enforced.|أوقات الوصول تقديرية للفحص؛ لم تُفرض قيود النوافذ الزمنية.
ETA unavailable|زمن الوصول غير متاح
Anytime|في أي وقت
No current optimized dispatch. Run the planner to calculate a new route.|لا توجد خطة محسّنة حاليًا. شغّل التخطيط لحساب مسار جديد.
Choose a point inside the outlined Cairo routing area.|اختر نقطة داخل منطقة التخطيط المحددة بالقاهرة.
Manual dispatch supports up to 100 stops.|يدعم التخطيط اليدوي حتى 100 نقطة توصيل.
Draft changed · optimize when ready|تم تعديل المسودة · حسّن المسارات عندما تكون جاهزًا
That point is outside the supported Cairo area.|هذه النقطة خارج منطقة القاهرة المدعومة.
Add delivery points|إضافة نقاط التوصيل
Draft mode · select the depot and delivery streets|وضع المسودة · حدّد المستودع وشوارع التوصيل
No depot placed|لم يُحدد المستودع
Remove|إزالة
Place a depot on the map first.|حدّد المستودع على الخريطة أولًا.
Add at least one delivery stop.|أضف نقطة توصيل واحدة على الأقل.
Click the new depot location on the map.|اضغط على موقع المستودع الجديد على الخريطة.
Click delivery streets on the map.|اضغط على شوارع التوصيل على الخريطة.
Clear the current unsaved delivery draft?|هل تريد مسح مسودة التوصيل الحالية غير المحفوظة؟
Loading points|جارٍ تحميل النقاط
Select deliveries|اختر نقاط التوصيل
Upload a CSV and enter the depot and departure time.|ارفع ملف CSV وأدخل موقع المستودع ووقت الانطلاق.
Ready to optimize.|جاهز لتحسين المسارات.
Extract the complete V2 bundle to enable optimization.|استخرج الحزمة الكاملة للإصدار الثاني لتفعيل تحسين المسارات.
Review input|راجع البيانات المدخلة
Routes reset. Optimize again when ready.|تمت إعادة ضبط المسارات. حسّن المسارات مجددًا عندما تكون جاهزًا.
Routes reset. Upload the original CSV to optimize again.|تمت إعادة ضبط المسارات. ارفع ملف CSV الأصلي للتحسين مجددًا.
Fleet updated. Optimize to calculate new routes.|تم تحديث الأسطول. حسّن المسارات لحساب مسارات جديدة.
CSV exceeds 100 KB.|حجم ملف CSV يتجاوز 100 كيلوبايت.
Synthetic sample loaded · edit or upload your own CSV|تم تحميل المثال الافتراضي · عدّله أو ارفع ملف CSV الخاص بك
Sample unavailable.|المثال غير متاح.
Download sample|تنزيل المثال
Capacity|السعة
Optimizing…|جارٍ تحسين المسارات…
Optimizing your delivery routes…|جارٍ تحسين مسارات التوصيل…
Upload a CSV or load the sample first.|ارفع ملف CSV أو حمّل المثال أولًا.
Dispatch plan generated.|تم إنشاء خطة التوصيل.
TomTom snapshot|لقطة بيانات TomTom
Previous TomTom snapshot|لقطة بيانات TomTom السابقة
Live traffic unavailable · Static estimates|بيانات المرور المباشرة غير متاحة · تقديرات ثابتة
Last update failed|فشل التحديث الأخير
Refresh limit reached|تم بلوغ حد التحديثات
Refreshing traffic and estimated routes…|جارٍ تحديث بيانات المرور والمسارات المقدّرة…
Traffic update could not produce a feasible plan. Previous plan retained; review before dispatch.|تعذّر إنشاء خطة ممكنة بعد تحديث حالة المرور. تم الاحتفاظ بالخطة السابقة؛ راجعها قبل بدء التوصيل.
Live travel estimates refreshed.|تم تحديث تقديرات زمن القيادة المباشرة.
Live traffic unavailable. Displaying static estimates.|بيانات المرور المباشرة غير متاحة. يتم عرض التقديرات الثابتة.
Traffic refresh not applied|لم يُطبّق تحديث المرور
Saved result restored. Upload a CSV or load sample to re-optimize.|تمت استعادة الخطة المحفوظة. ارفع ملف CSV أو حمّل المثال للتحسين مجددًا.
Saved dispatch restored · select a new input to calculate another plan|تمت استعادة خطة التوصيل المحفوظة · اختر بيانات جديدة لحساب خطة أخرى
Ready to plan.|جاهز للتخطيط.
Missing trained artifacts. Extract the complete V2 bundle.|ملفات النماذج المدرّبة غير موجودة. استخرج الحزمة الكاملة للإصدار الثاني.
Remaining duration|المدة المتبقية
Remaining drive|القيادة المتبقية
Remaining service|التسليم المتبقي
Pending stops|النقاط المتبقية
Active vehicles|المركبات النشطة
Click a location on the map…|اضغط على موقع بالخريطة…
Change delivery location|تغيير موقع التوصيل
Live traffic is not configured. See the project setup guide.|لم تُضبط حركة المرور المباشرة. راجع دليل إعداد المشروع.
Snapshot expired — waiting for automatic update.|انتهت صلاحية لقطة البيانات · بانتظار التحديث التلقائي.
Snapshot expired — refresh before replanning.|انتهت صلاحية لقطة البيانات · حدّثها قبل إعادة التخطيط.
Test congestion active; live traffic off.|اختبار الازدحام نشط؛ بيانات المرور المباشرة متوقفة.
Live updates enabled; static estimates until a successful snapshot.|التحديث المباشر مفعّل؛ تُستخدم تقديرات ثابتة حتى نجاح الحصول على لقطة حديثة.
Using static road estimates. Enable live traffic to update automatically.|يتم استخدام تقديرات شبكة الطرق الثابتة. فعّل المرور المباشر للتحديث تلقائيًا.
All deliveries processed; automatic updates paused.|تمت معالجة جميع عمليات التوصيل؛ توقفت التحديثات التلقائية.
Manage dispatch|إدارة عملية التوصيل
Replan the remaining deliveries as conditions change.|أعد تخطيط عمليات التوصيل المتبقية عند تغيّر الظروف.
Dynamic dispatch|التوصيل الديناميكي
Simulated congestion|ازدحام افتراضي
Simulation|محاكاة
Static road estimates|تقديرات شبكة طرق ثابتة
No live tracking|لا يوجد تتبع مباشر
Pending|قيد الانتظار
Completed|مكتملة
Cancelled|ملغاة
Starting local dispatch simulation…|جارٍ بدء محاكاة التوصيل…
Dispatch started. Complete a stop or change an order or traffic conditions.|بدأت عملية التوصيل. أكمل نقطة أو عدّل طلبًا أو حالة المرور.
Refreshing live traffic…|جارٍ تحديث حالة المرور المباشرة…
Completing delivery…|جارٍ إكمال نقطة التوصيل…
Replanning remaining deliveries…|جارٍ إعادة تخطيط التوصيلات المتبقية…
Live traffic monitoring active.|متابعة حركة المرور المباشرة نشطة.
Update not applied|لم يُطبّق التحديث
Selecting location… click a street inside Cairo.|جارٍ اختيار الموقع… اضغط على شارع داخل القاهرة.
Click a street inside the outlined Cairo routing area.|اضغط على شارع داخل منطقة تخطيط المسارات المحددة بالقاهرة.
Outside service area. Pick a Cairo street.|خارج منطقة التوصيل. اختر شارعًا بالقاهرة.
Choose a location inside the outlined Cairo routing area.|اختر موقعًا داخل منطقة التخطيط المحددة بالقاهرة.
✓ Location selected|✓ تم تحديد الموقع
Location selected. Apply the change when ready.|تم اختيار الموقع. طبّق التغيير عند الانتهاء.
Enter both window times with closing after opening.|أدخل بداية النافذة ونهايتها بحيث تكون النهاية بعد البداية.
Stop completed. Remaining routes recalculated from the vehicle checkpoint.|تم إكمال نقطة التوصيل. تم حساب المسارات المتبقية انطلاقًا من آخر نقطة للمركبة.
New order loaded onto selected vehicle. Remaining stops reoptimized.|تمت إضافة الطلب الجديد إلى المركبة المختارة. أُعيد تحسين النقاط المتبقية.
Order cancelled. Its parcel stays aboard; remaining stops reoptimized.|تم إلغاء الطلب، ويظل طرده في المركبة. أُعيد تحسين النقاط المتبقية.
Simulated congestion applied. Driving times and remaining routes updated.|تم تطبيق الازدحام الافتراضي وتحديث أزمنة القيادة والمسارات المتبقية.
Traffic scenario cleared. Remaining routes use static road estimates.|تم إلغاء سيناريو الازدحام. تستخدم المسارات المتبقية تقديرات الطرق الثابتة.
Live traffic enabled. Automatic updates every 10 minutes.|تم تفعيل حركة المرور المباشرة والتحديث التلقائي كل 10 دقائق.
Live traffic switched off. Estimates now use static roads.|تم إيقاف حركة المرور المباشرة. تُستخدم الآن تقديرات شبكة الطرق الثابتة.
Live road speeds refreshed; remaining times updated.|تم تحديث سرعات الطرق المباشرة والأزمنة المتبقية.
Automatic traffic update received.|تم استلام تحديث تلقائي لحركة المرور.
Dispatch status refreshed.|تم تحديث حالة التوصيل.
Return to the original plan? Current dispatch progress will be discarded and automatic traffic updates will stop.|هل تريد العودة إلى الخطة الأصلية؟ سيُحذف تقدّم عملية التوصيل الحالية وتتوقف تحديثات المرور التلقائية.
Simulation ended. Original delivery plan restored.|انتهت المحاكاة وتمت استعادة خطة التوصيل الأصلية.
Offline names unavailable|أسماء الشوارع دون إنترنت غير متاحة
Street basemap · OpenStreetMap|خريطة الشوارع · OpenStreetMap
Online tiles unavailable · showing local road network|خرائط الإنترنت غير متاحة · يتم عرض شبكة الطرق المحلية
Named Cairo street map · offline|خريطة شوارع القاهرة بأسمائها · دون إنترنت
Loading street tiles · online|جارٍ تحميل خريطة الشوارع · متصل بالإنترنت
Local Cairo road network · offline|شبكة طرق القاهرة المحلية · دون إنترنت
Local map · Cairo streets only|خريطة محلية · شوارع القاهرة فقط
VEHICLE CHECKPOINT|نقطة توقف المركبة
COMPLETED DELIVERY|تم التوصيل
ORIGIN|نقطة الانطلاق
DELIVERY STOP|نقطة التوصيل
Distribution depot|مستودع التوزيع
Unassigned|غير مخصّصة
Depot|المستودع
╌ Driver baseline|╌ مسار السائق المرجعي
● Delivery stop|● نقطة توصيل
V Vehicle checkpoint|V نقطة توقف المركبة
✓ Completed|✓ مكتملة
Move depot|نقل المستودع
◆ Draft depot|◆ مستودع المسودة
● Draft delivery stops|● نقاط توصيل المسودة
Zoom in|تكبير
Zoom out|تصغير
Close popup|إغلاق التفاصيل
Local storage limit reached. Remove an older saved dispatch.|تم بلوغ الحد الأقصى للتخزين المحلي. احذف خطة محفوظة قديمة.
No saved dispatches yet. Optimize a route and select Save dispatch.|لا توجد خطط توصيل محفوظة بعد. حسّن مسارًا واختر «حفظ خطة التوصيل».
Local input|بيانات محلية
Drive|القيادة
Open plan|فتح الخطة
Delete|حذف
Saved dispatch removed.|تم حذف خطة التوصيل المحفوظة.
Dispatch saved in this browser.|تم حفظ خطة التوصيل في هذا المتصفح.
Failed to fetch|تعذّر الاتصال بالخادم
Load failed|تعذّر التحميل
NetworkError when attempting to fetch resource.|حدث خطأ في الاتصال بالشبكة.
Invalid dynamic dispatch seed.|بيانات بدء عملية التوصيل غير صالحة.
Invalid fleet capacity.|سعة الأسطول غير صالحة.
Invalid vehicle assignments.|توزيع الطلبات على المركبات غير صالح.
Reserved vehicle checkpoint identifier used as a delivery ID.|استُخدم معرّف مخصص لنقطة توقف المركبة كمعرّف توصيل.
Each order must belong to exactly one vehicle.|يجب أن يكون كل طلب تابعًا لمركبة واحدة فقط.
Dispatch points must be inside the supported Cairo area.|يجب أن تقع نقاط التوصيل داخل منطقة القاهرة المدعومة.
Remaining route timing is unavailable.|الأزمنة المتبقية للمسار غير متاحة.
Choose a vehicle with a pending next stop.|اختر مركبة لديها نقطة توصيل تالية معلّقة.
Order has already been processed.|تمت معالجة الطلب مسبقًا.
Only a remaining order can be cancelled.|لا يمكن إلغاء إلا طلب متبقٍ.
Select a vehicle and stay within 100 dispatch records.|اختر مركبة ولا تتجاوز 100 سجل توصيل.
New orders must be inside the Cairo routing area.|يجب أن تكون الطلبات الجديدة داخل منطقة التخطيط بالقاهرة.
Enter a positive parcel count and volume.|أدخل عددًا وحجمًا موجبَين للطرود.
No live snapshot available.|لا تتوفر لقطة بيانات مباشرة.
Unknown dispatch event.|حدث توصيل غير معروف.
Choose a congestion area inside Cairo, 100–1500 m radius, and slowdown between 1 and 5.|اختر منطقة ازدحام داخل القاهرة بنصف قطر من 100 إلى 1500 متر ومعامل إبطاء بين 1 و5.
Live traffic requires OPTIMILE_TOMTOM_KEY on the local server.|تتطلب بيانات المرور المباشرة إعداد مفتاح OPTIMILE_TOMTOM_KEY على الخادم المحلي.
Install requirements.txt to enable live traffic.|ثبّت متطلبات requirements.txt لتفعيل بيانات المرور المباشرة.
Live traffic unavailable: check the API key or free usage limit.|بيانات المرور المباشرة غير متاحة. تحقّق من مفتاح API أو حد الاستخدام المجاني.
No usable live traffic samples were returned; previous snapshot unchanged.|لم يتم إرجاع قياسات مرور مباشرة قابلة للاستخدام؛ بقيت اللقطة السابقة دون تغيير.
Live traffic snapshot is older than fifteen minutes. Refresh it or switch to static estimates before replanning.|عمر لقطة المرور المباشرة أكثر من 15 دقيقة. حدّثها أو انتقل للتقديرات الثابتة قبل إعادة التخطيط.
Live samples did not reliably match Cairo road geometry; previous snapshot unchanged.|لم تتطابق قياسات المرور المباشرة مع شبكة طرق القاهرة بصورة موثوقة؛ بقيت اللقطة السابقة دون تغيير.
Unknown traffic source.|مصدر بيانات المرور غير معروف.
Hosted traffic requires persistent budget storage.|يتطلب المرور المباشر المستضاف تخزينًا دائمًا لحد الاستخدام.
Hosted traffic budget record is invalid.|سجل حد استخدام المرور المباشر غير صالح.
Demo runtime assets not ready.|ملفات تشغيل النسخة التجريبية غير جاهزة.
Unknown synthetic route.|مسار افتراضي غير معروف.
Invalid synthetic route provenance.|مصدر بيانات المسار الافتراضي غير صالح.
Choose uniform or individual capacity, not both.|اختر سعة موحّدة أو سعة لكل مركبة، وليس الخيارين معًا.
Provide one finite positive capacity per vehicle.|أدخل سعة موجبة وصالحة لكل مركبة.
Trained V2 artifacts are missing.|ملفات النماذج المدرّبة للإصدار الثاني غير موجودة.
Local custom planning supports at most 100 stops.|يدعم التخطيط المحلي المخصّص حتى 100 نقطة توصيل.
Both time-window bounds are required.|يجب إدخال حدّي النافذة الزمنية.
Unknown demo dispatch.|خطة تجريبية غير معروفة.
Invalid demo dispatch provenance.|مصدر بيانات الخطة التجريبية غير صالح.
Local sample dataset missing.|بيانات المثال المحلي غير موجودة.
Optional offline named basemap is unavailable.|خريطة الشوارع الاختيارية دون إنترنت غير متاحة.
Dispatch session expired or the server restarted. Start a new simulation.|انتهت جلسة التوصيل أو أُعيد تشغيل الخادم. ابدأ محاكاة جديدة.
Too many active local dispatches. End one before starting another.|يوجد عدد كبير من عمليات التوصيل النشطة. أنهِ إحداها قبل بدء أخرى.
Dispatch has a newer update. Refresh its current state.|يوجد تحديث أحدث لعملية التوصيل. حدّث حالتها الحالية.
Set OPTIMILE_TOMTOM_KEY on the local server to use live traffic.|اضبط مفتاح OPTIMILE_TOMTOM_KEY على الخادم المحلي لاستخدام المرور المباشر.
No deliveries remaining; live traffic is not needed.|لا توجد توصيلات متبقية؛ لا حاجة لبيانات المرور المباشرة.
No usable live traffic snapshot is available.|لا تتوفر لقطة مرور مباشرة قابلة للاستخدام.
Demo is processing another request. Please try again shortly.|تعالج النسخة التجريبية طلبًا آخر. حاول مرة أخرى بعد قليل.
Central Cairo|وسط القاهرة
Simulation estimates|تقديرات المحاكاة
Static roads|طرق ثابتة
Internet required|يتطلب اتصالًا بالإنترنت
Connection and device storage|حالة الاتصال والتخزين على الجهاز
Retry synchronization|إعادة محاولة المزامنة
Export offline progress|تصدير تقدّم التوصيل دون إنترنت
Online · preparing offline map…|متصل بالإنترنت · جارٍ تجهيز خريطة الاستخدام دون إنترنت…
New app version ready. Reopen the app when convenient.|يتوفر إصدار جديد من التطبيق. أعد فتحه في الوقت المناسب.
Online · offline map ready on this device.|متصل بالإنترنت · الخريطة جاهزة للاستخدام دون إنترنت على هذا الجهاز.
Offline · saved route only. No new optimization or live traffic.|دون إنترنت · المسار المحفوظ فقط. لا يمكن تحسين المسارات من جديد أو تحديث المرور المباشر.
Synchronization needs attention. Local progress is preserved.|تعذّرت المزامنة وتحتاج إلى مراجعة. تقدّمك المحلي محفوظ.
Connecting · saved deliveries are waiting to synchronize.|جارٍ الاتصال · نقاط التوصيل المحفوظة بانتظار المزامنة.
Offline storage is not available in this browser.|التخزين دون إنترنت غير متاح في هذا المتصفح.
Saved offline dispatch uses an unsupported version.|خطة التوصيل المحفوظة دون إنترنت تستخدم إصدارًا غير مدعوم.
Could not read saved offline dispatch.|تعذّرت قراءة خطة التوصيل المحفوظة دون إنترنت.
Another tab changed the saved dispatch. Reopen this page before continuing.|تم تعديل خطة التوصيل المحفوظة في تبويب آخر. أعد فتح هذه الصفحة قبل المتابعة.
Could not save offline progress. Check device storage.|تعذّر حفظ التقدّم دون إنترنت. تحقّق من مساحة التخزين على الجهاز.
A different dispatch is already saved on this device. Reopen it before starting another.|توجد خطة توصيل أخرى محفوظة بالفعل على هذا الجهاز. أعد فتحها قبل بدء خطة أخرى.
Unsynced deliveries must be reconciled before replacing this checkpoint.|يجب مزامنة التوصيلات غير المزامنة قبل استبدال نقطة التوقف الحالية.
Saved progress changed during synchronization. Reopen the dispatch.|تغيّر التقدّم المحفوظ أثناء المزامنة. أعد فتح خطة التوصيل.
The saved sequence changed. Export your offline progress before continuing.|تغيّر ترتيب نقاط التوصيل المحفوظ. صدّر التقدّم المحفوظ دون إنترنت قبل المتابعة.
Saved route is incomplete.|المسار المحفوظ غير مكتمل.
Saved route geometry does not match the next stop.|المسار المحفوظ لا يتطابق مع موقع النقطة التالية.
No saved active dispatch.|لا توجد عملية توصيل نشطة ومحفوظة.
Open the app online first, optimize and start a dispatch to save it on this device. Wait until the offline map is ready. You can install the app from your browser or add it to your home screen. While offline, view your saved route and complete the next stops. New optimization, added or cancelled orders and live traffic need a connection. Completed stops synchronize in order when you reconnect. If synchronization cannot be recovered, export your saved progress before returning to the planner. Device storage may be cleared by the browser; save only fictional demo stops on a device you trust.|افتح التطبيق أولًا أثناء الاتصال بالإنترنت، وحسّن المسارات ثم ابدأ عملية التوصيل لحفظها على هذا الجهاز. انتظر حتى تصبح الخريطة جاهزة للاستخدام دون إنترنت. يمكنك تثبيت التطبيق من المتصفح أو إضافته إلى الشاشة الرئيسية. عند انقطاع الإنترنت، يمكنك عرض مسارك المحفوظ وإكمال النقاط التالية. يتطلب تحسين مسار جديد وإضافة الطلبات أو إلغاؤها وتحديث حركة المرور اتصالًا بالإنترنت. تتم مزامنة النقاط المكتملة بالترتيب عند عودة الاتصال. إذا تعذّر استئناف المزامنة، صدّر تقدّمك المحفوظ قبل العودة إلى التخطيط. قد يمسح المتصفح بيانات الجهاز؛ احفظ فقط نقاطًا تجريبية افتراضية على جهاز تثق به.
Not connected|غير متصل
Network connection unavailable.|الاتصال بالشبكة غير متاح.
Invalid server response.|استجابة الخادم غير صالحة.
Server temporarily unavailable.|الخادم غير متاح مؤقتًا.
Route is ready, but this device could not save it for offline use.|المسار جاهز، لكن تعذّر حفظه على هذا الجهاز للاستخدام دون إنترنت.
Connect to the internet to optimize a new route.|اتصل بالإنترنت لتحسين مسار جديد.
Offline · saved travel estimates; live traffic paused.|دون إنترنت · تقديرات زمن القيادة محفوظة؛ تحديث المرور المباشر متوقف.
Connect to the internet to plan your first dispatch.|اتصل بالإنترنت لتخطيط عملية التوصيل الأولى.
Saved route opened from this device. Connect to start a dispatch.|تم فتح المسار المحفوظ على هذا الجهاز. اتصل بالإنترنت لبدء التوصيل.
Offline or unsynced progress · live traffic and order changes are paused.|دون إنترنت أو هناك تقدّم بانتظار المزامنة · تحديثات المرور المباشرة وتعديل الطلبات متوقفة.
Saved travel estimates · await a fresh traffic update.|تقديرات زمن القيادة المحفوظة · بانتظار تحديث بيانات المرور.
Dispatch saved on this device. If server recovery fails, export offline progress.|تم حفظ عملية التوصيل على هذا الجهاز. إذا تعذّرت استعادة جلسة الخادم، صدّر التقدم المحفوظ دون اتصال.
Dispatch saved on this device. Complete stops even without a connection.|تم حفظ عملية التوصيل على هذا الجهاز. يمكنك إكمال النقاط حتى دون اتصال.
Dispatch started online. Offline storage is unavailable on this device.|بدأت عملية التوصيل عبر الإنترنت. التخزين دون إنترنت غير متاح على هذا الجهاز.
Offline storage is unavailable. Connect before completing a stop.|التخزين دون إنترنت غير متاح. اتصل بالإنترنت قبل إكمال نقطة.
Stop completed locally. Progress saved on this device.|تم إكمال النقطة محليًا وحفظ التقدّم على هذا الجهاز.
Dispatch session expired or the server restarted. Restore your saved checkpoint.|انتهت جلسة التوصيل أو أُعيد تشغيل الخادم. استعد نقطة التوقف المحفوظة.
This dispatch was ended. Export your offline progress.|تم إنهاء عملية التوصيل هذه. صدّر التقدّم المحفوظ دون إنترنت.
Too many active local dispatches. Try again shortly.|يوجد عدد كبير من عمليات التوصيل النشطة. حاول مجددًا بعد قليل.
Next delivery changed. Refresh before completing this stop.|تغيّرت نقطة التوصيل التالية. حدّث الحالة قبل إكمال هذه النقطة.
Invalid recovery checkpoint.|نقطة التوقف المخصصة للاستعادة غير صالحة.
Invalid or unavailable recovery checkpoint.|نقطة التوقف المخصصة للاستعادة غير صالحة أو غير متاحة.
Invalid recovery checkpoint size.|حجم بيانات نقطة التوقف المخصصة للاستعادة غير صالح.
Recovery checkpoint expired. Export your offline progress.|انتهت صلاحية نقطة التوقف المخصصة للاستعادة. صدّر التقدّم المحفوظ دون إنترنت.
Invalid recovery revision.|إصدار نقطة التوقف المخصصة للاستعادة غير صالح.
Server session expired. Export your saved offline progress.|انتهت جلسة الخادم. صدّر التقدّم المحفوظ دون إنترنت.
Saved delivery conflicts with server progress. Export your offline progress.|تتعارض نقطة توصيل محفوظة مع التقدّم على الخادم. صدّر التقدّم المحفوظ دون إنترنت.
Server route order changed. Local progress is preserved; retry or export it.|تغيّر ترتيب المسار على الخادم. تقدّمك المحلي محفوظ؛ أعد المحاولة أو صدّره.
Offline deliveries synchronized successfully.|تمت مزامنة نقاط التوصيل المكتملة دون إنترنت بنجاح.
Sync not completed|لم تكتمل المزامنة
Discard this dispatch and its unsynced completions? Export progress first if you need to keep it.|هل تريد حذف عملية التوصيل هذه والنقاط المكتملة غير المزامنة؟ صدّر التقدّم أولًا إذا كنت تحتاج إلى الاحتفاظ به.
Saved dispatch opened. Checking server progress.|تم فتح عملية التوصيل المحفوظة. جارٍ التحقّق من التقدّم على الخادم.
Saved dispatch opened offline. You can complete the next stops.|تم فتح عملية التوصيل المحفوظة دون إنترنت. يمكنك إكمال النقاط التالية.
Offline dispatch|التوصيل دون إنترنت
Install app|تثبيت التطبيق
Install OptiMile|تثبيت OptiMile
iPhone or iPad|آيفون أو آيباد
Open this site in Safari, tap Share, choose Add to Home Screen, then tap Add.|افتح الموقع في Safari، واضغط مشاركة، ثم اختر إضافة إلى الشاشة الرئيسية واضغط إضافة.
Android or desktop|أندرويد أو الكمبيوتر
Open the browser menu and choose Install app or Add to Home Screen, if available.|افتح قائمة المتصفح واختر تثبيت التطبيق أو إضافة إلى الشاشة الرئيسية، إن كان الخيار متاحًا.
Open OptiMile online first. Wait until the offline map is ready, then optimize and start a dispatch before disconnecting.|افتح OptiMile أولًا أثناء الاتصال بالإنترنت. انتظر حتى تصبح الخريطة دون اتصال جاهزة، ثم حسّن المسارات وابدأ التوصيل قبل فصل الإنترنت.
Done|تم
On iPhone or iPad: open OptiMile in Safari, tap Share, choose Add to Home Screen, then tap Add. On Android or desktop, use the browser's Install app or Add to Home Screen option if available.|على آيفون أو آيباد: افتح OptiMile في Safari، واضغط مشاركة، ثم اختر إضافة إلى الشاشة الرئيسية واضغط إضافة. على أندرويد أو الكمبيوتر استخدم خيار تثبيت التطبيق أو إضافة إلى الشاشة الرئيسية في المتصفح إن كان متاحًا.
Sync now|مزامنة الآن
Synchronize now|مزامنة الآن
Download progress|تنزيل التقدّم
Export progress|تصدير التقدّم
Resume dispatch|استئناف التوصيل
Reconnect to sync|أعد الاتصال لإتمام المزامنة
Local progress saved|تم حفظ التقدّم محليًا
Sync pending|بانتظار المزامنة
Syncing…|جارٍ المزامنة…
Synced|تمت المزامنة
`.trim().split("\n");

  const dictionary = new Map(entries.map(line => {
    const split = line.lastIndexOf("|");
    return [line.slice(0, split), line.slice(split + 1)];
  }));
  const rules = [
    [/^Cairo demo (\d+) · (\d+) stops$/, (_, a,b) => `مثال القاهرة ${a} · ${b} نقطة`],
    [/^Vehicle (\d+) \(L\)$/, (_, a) => `المركبة ${a} (لتر)`],
    [/^Vehicle (\d+) checkpoint$/, (_, a) => `نقطة توقف المركبة ${a}`],
    [/^Vehicle (\d+)$/, (_, a) => `المركبة ${a}`],
    [/^Show (.+) on map$/, (_, a) => `عرض ${a} على الخريطة`],
    [/^Move (.+)$/, (_, a) => `نقل ${a}`],
    [/^(.+) (packages|volume|largest|start|end)$/, (_, a,b) =>
      `${a} - ${{packages:"الطرود",volume:"الحجم",largest:"أكبر طرد",start:"البداية",end:"النهاية"}[b]}`],
    [/^Delete "(.+)" from this browser\?$/, (_, a) => `هل تريد حذف «${a}» من هذا المتصفح؟`],
    [/^Refresh in (\d+)s$/, (_, a) => `التحديث خلال ${a} ث`],
    [/^Last update (.+)$/, (_, a) => `آخر تحديث ${a}`],
    [/^Next(?: update)? in (\d+) min$/, (_, a) => `التحديث التالي خلال ${a} د`],
    [/^Next #(\d+)$/, (_, a) => `التالية رقم ${a}`],
    [/^([\d,.]+) delivery sequences changed$/, (_, a) => `تغيّر ترتيب التوصيل في ${a} مركبة`],
    [/^([\d,.]+) vehicle stop orders changed\.$/, (_, a) => `تغيّر ترتيب نقاط التوصيل في ${a} مركبة.`],
    [/^([\d,.]+)\/([\d,.]+) probes$/, (_, a,b) => `${a}/${b} قياس مرور`],
    [/^([\d,.]+) matched directed edges$/, (_, a) => `${a} مقطع طريق مطابق`],
    [/^([\d,.]+)× within area$/, (_, a) => `معامل ${a}× داخل المنطقة`],
    [/^(.+) estimated added delay$/, (_, a) => `تأخير إضافي مقدّر: ${translate(a)}`],
    [/^([\d,.]+) stops selected$/, (_, a) => `تم اختيار ${a} نقطة`],
    [/^([\d,.]+) delivery stops$/, (_, a) => `${a} نقطة توصيل`],
    [/^([\d,.]+) \/ ([\d,.]+) stops$/, (_, a,b) => `${a} / ${b} نقطة`],
    [/^([\d,.]+) stops$/, (_, a) => `${a} نقطة`],
    [/^([\d,.]+) unsynced completions$/, (_, a) => `${a} نقطة مكتملة بانتظار المزامنة`],
    [/^([\d,.]+) pending$/, (_, a) => `${a} متبقية`],
    [/^([\d,.]+) remaining$/, (_, a) => `${a} متبقية`],
    [/^([\d,.]+) completed$/, (_, a) => `${a} مكتملة`],
    [/^([\d,.]+) cancelled$/, (_, a) => `${a} ملغاة`],
    [/^([\d,.]+) L free$/, (_, a) => `${a} لتر متاح`],
    [/^([\d,.]+) L$/, (_, a) => `${a} لتر`],
    [/^([\d,.]+) EGP$/, (_, a) => `${a} ج.م`],
    [/^([\d,.]+)% capacity$/, (_, a) => `${a}٪ من السعة`],
    [/^([\d,.]+|—) packages$/, (_, a) => `${a} طرد`],
    [/^([\d,.]+) min service$/, (_, a) => `${a} د للتسليم`],
    [/^([\d,.]+) min$/, (_, a) => `${a} د`],
    [/^(\d+)h (\d+)m$/, (_, a,b) => `${a} س ${b} د`],
    [/^(\d+)m$/, (_, a) => `${a} د`],
    [/^(.+) drive$/, (_, a) => `القيادة: ${translate(a)}`],
    [/^(.+) complete$/, (_, a) => `الانتهاء: ${translate(a)}`],
    [/^Checkpoint (.+)$/, (_, a) => `نقطة التوقف ${a}`],
    [/^Expected finish (.+)$/, (_, a) => `الانتهاء المتوقع ${a}`],
    [/^sequence (.+)$/, (_, a) => `الترتيب ${a}`],
    [/^ETA (.+)$/, (_, a) => `الوصول المتوقع ${a}`],
    [/^Window (.+)$/, (_, a) => `النافذة الزمنية ${a}`],
    [/^Depot: (.+)$/, (_, a) => `المستودع: ${a}`],
    [/^Synthetic reference saving: ([\d,.\-]+)% vs simulated driver\.$/, (_, a) => `التوفير مقارنة بالسائق الافتراضي: ${a}٪.`],
    [/^([^:]+): enter valid parcels and volumes \(largest parcel cannot exceed total\)\.$/, (_, a) => `${a}: أدخل عددًا وأحجامًا صالحة للطرود (لا يجوز أن يتجاوز حجم أكبر طرد الحجم الإجمالي).`],
    [/^([^:]+): enter both local window times with closing after opening\.$/, (_, a) => `${a}: أدخل وقتي النافذة المحلية بحيث تأتي النهاية بعد البداية.`],
    [/^([^:]+): delivery window closes before departure\.$/, (_, a) => `${a}: تنتهي نافذة التوصيل قبل الانطلاق.`],
    [/^CSV requires: (.+)$/, (_, a) => `يتطلب ملف CSV الحقول: ${a}`],
    [/^Unexpected extra value on CSV row (\d+)\.$/, (_, a) => `قيمة إضافية غير متوقعة في صف CSV رقم ${a}.`],
    [/^CSV row (\d+): (.+)$/, (_, a,b) => `صف CSV رقم ${a}: ${translate(b)}`],
    [/^(Vehicle \d+) cannot carry the remaining parcels with its configured capacity\.$/, (_, a) => `لا تستطيع ${translate(a)} حمل الطرود المتبقية بالسعة المحددة لها.`],
  ];

  function translate(source) {
    const clean = source.trim().replace(/\s+/g, " ");
    if (!clean) return source;
    if (dictionary.has(clean)) return dictionary.get(clean);
    for (const [pattern, render] of rules) {
      const match = clean.match(pattern);
      if (match) return render(...match);
    }
    if (clean.includes(" · ")) {
      const parts = clean.split(" · ");
      return parts.map(part => {
        if (part === "ready") return "جاهز";
        if (part === "completed") return "مكتملة";
        return translate(part);
      }).join(" · ");
    }
    // Several presentation messages concatenate complete sentences. Do not
    // tokenize arbitrary text or change identifiers/paths or numeric decimals.
    const parts = clean.split(/(?<=[.!?]) (?=[A-Z])/);
    if (parts.length > 1) {
      const localized = parts.map(translate);
      if (localized.some((p, i) => p !== parts[i])) return localized.join(" ");
    }
    return source;
  }

  let language = "en";
  try { if (localStorage.getItem("optimile-language") === "ar") language = "ar"; } catch {}
  const t = source => language === "ar" && typeof source === "string" ? translate(source) : source;
  const originals = new WeakMap();
  const originalAttrs = new WeakMap();
  // Never translate customer labels, input values, raw map names/attribution,
  // or the delivery ID column. Keep form submit values canonical.
  const noTranslate = [
    "[data-no-translate]", "#language", "script", "style", "textarea", "pre", "code",
    "[contenteditable]", ".local-map-label", ".leaflet-control-attribution",
    ".map-pin", ".saved-title", "#stops-table td:nth-child(3)",
    "#dynamic-table td:nth-child(3)", "#draft-table td:first-child"
  ].join(",");
  const attributes = ["title", "aria-label", "placeholder", "alt"];

  function localized(original) {
    if (language === "en") return original;
    const text = translate(original);
    if (text === original) return original;
    // Preserve indentation and leading/trailing whitespace in label text nodes.
    return (original.match(/^\s*/)?.[0] || "") + text +
      (original.match(/\s*$/)?.[0] || "");
  }
  function updateText(node) {
    if (!node.parentElement || node.parentElement.closest(noTranslate)) return;
    const previous = originals.get(node);
    const original = previous && node.data === previous.rendered ? previous.original : node.data;
    const rendered = localized(original);
    originals.set(node, { original, rendered });
    if (node.data !== rendered) node.data = rendered;
  }
  function updateAttribute(element, name) {
    if (!element.hasAttribute(name) || element.closest(noTranslate)) return;
    // Marker titles can contain externally supplied stop IDs; translate only
    // their known UI phrasing. The supplied identifier remains untouched.
    let records = originalAttrs.get(element);
    if (!records) originalAttrs.set(element, records = new Map());
    const current = element.getAttribute(name);
    const previous = records.get(name);
    const original = previous && previous.rendered === current ? previous.original : current;
    const rendered = localized(original);
    records.set(name, { original, rendered });
    if (current !== rendered) element.setAttribute(name, rendered);
  }
  function updateElement(element) {
    if (element.closest(noTranslate)) return;
    if (element.tagName === "OPTION" && !element.hasAttribute("value")) {
      // Native selects historically use their text as the value. Freeze the
      // original before localization so application logic never sees Arabic.
      element.value = element.textContent;
    }
    for (const name of attributes) updateAttribute(element, name);
  }
  function updateTree(node) {
    if (node.nodeType === Node.TEXT_NODE) { updateText(node); return; }
    if (node.nodeType !== Node.ELEMENT_NODE || node.closest(noTranslate)) return;
    updateElement(node);
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(child) {
        if (child.nodeType === Node.ELEMENT_NODE && child.matches(noTranslate))
          return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    let child;
    while ((child = walker.nextNode())) {
      if (child.nodeType === Node.TEXT_NODE) updateText(child);
      else updateElement(child);
    }
  }
  let observer;
  function applyLanguage() {
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.documentElement.dataset.language = language;
    const button = document.getElementById("language");
    if (button) {
      button.textContent = language === "ar" ? "English" : "العربية";
      button.setAttribute("lang", language === "ar" ? "en" : "ar");
      button.setAttribute("aria-label", language === "ar" ? "Switch to English" : "التبديل إلى العربية");
      button.title = language === "ar" ? "Switch to English" : "التبديل إلى العربية";
    }
    if (document.documentElement) updateTree(document.documentElement);
    try { localStorage.setItem("optimile-language", language); } catch {}
    window.dispatchEvent(new CustomEvent("optimile-language-change", { detail: { language } }));
  }
  function setLanguage(value) {
    if (value !== "en" && value !== "ar") return;
    language = value;
    applyLanguage();
  }
  function init() {
    applyLanguage();
    const button = document.getElementById("language");
    button?.addEventListener("click", () => setLanguage(language === "ar" ? "en" : "ar"));
    observer = new MutationObserver(records => {
      for (const record of records) {
        if (record.type === "characterData") updateText(record.target);
        else if (record.type === "attributes") updateAttribute(record.target, record.attributeName);
        else for (const node of record.addedNodes) updateTree(node);
      }
    });
    observer.observe(document.documentElement, {
      childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: attributes
    });
  }

  window.OptiI18n = Object.freeze({
    t, setLanguage, get language() { return language; },
    confirm: message => window.confirm(t(message)),
    alert: message => window.alert(t(message)),
    addTranslations(mapping) {
      for (const [original, localized] of Object.entries(mapping)) dictionary.set(original, localized);
      if (document.body) applyLanguage();
    }
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else init();
})();
