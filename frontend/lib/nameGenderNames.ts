// First names whose usual gender is clear, for lib/nameGender.ts. A name given to women and men alike (Kiran, Suman, Jyoti, Manpreet ...)
// belongs in UNCLEAR, never in one of the lists: then nothing is filled in and HR chooses.

const words = (text: string): ReadonlySet<string> => new Set(text.trim().split(/\s+/));

export const MALE_NAMES = words(`
aarav abdul abhay abhijit abhilash abhinav abhishek adam adarsh aditya ahmed ajay ajit akash akbar akhil akram akshay alan albert ali
alok amar amit amitabh amol anand ananth andrew aneesh anil aniket anirudh ankit ankur anthony anup anurag arif arjun arnav arun arvind aryan
ashish ashok ashwin asif atul avinash ayaan ayush azhar babu balaji balu bharat bharath bhargav bhaskar bhavesh bhushan bhuvan brian
chandan charan charles chetan chirag christopher daniel darshan david debashish deepak dev devendra dhananjay dhanush dharma dheeraj
dhruv dilip dinesh edward eshwar farhan faisal feroz francis gagan ganesh gaurav gautam george gopal gopi gopichand gokul govind govinda
gowtham guru gurudev habib hanuman hari harish harsh harshad harshit hemant hemanth henry himanshu hitesh hrithik ibrahim imran inder
irfan ishaan jack jagadeesh jagan jagdish jai jairam james jason javed jayanth jayesh jeevan jeff jitendra jitesh john joseph joshua kabir
kailash kalyan kamlesh kapil karan karim karthik kartik kashif kaushik kenneth ketan kevin khalid kishore koushik krishna krunal kumar
kunal kushal lalit lakshman laxman lokesh madhav madhukar mahendra mahesh mahmood manish manikanta manjunath manoj mark mathew matthew mayank
mayur michael mihir milind mithun mohammad mohammed mohamed mohan mohit mohsin moin mukesh mukund murali murthy mustafa nadeem nagaraj
nagarjuna nagesh nakul nandan nandu narasimha narayan narayana naren narendra naresh naveen navin neeraj nicholas nihal nikhil nilesh niranjan
nitesh nitin om omkar pankaj paul pavan pawan peter phani piyush prabhakar prabhas prabhu pradeep pradip prakash pramod pranav pranay prasad
prasanth prashant prashanth prateek pratik praveen pravin prem prithvi punit puneeth purushottam rafi raghav raghu raghuram rahim rahul raj raja
rajan rajat rajeev rajendra rajesh rajiv raju rakesh ram raman ramana ramesh ramakrishna ramu ranbir ranjith ranjit rao ravi ravinder raviteja
raymond richard rishabh rishi ritesh robert rohan rohit roshan ronald rupesh sachin sagar sahil sajid sameer samuel sandeep sanjay
sanjeev sanjiv sanket santhosh santosh sarath saravanan satish sathish satyajit saurabh sourav scott senthil shahid shahrukh shailesh shankar
sharath shashank shekar shekhar sheshu shiva shivam shivaji shravan shreyas shubham shyam siddharth siddhartha siva soham somesh sourabh
sreenivas sreenivasulu sridhar srikanth srinath srinivas srinivasa stephen steven subash subhash subramanyam sudarshan sudeep sudhakar sudhir
sujith sukumar sumanth sumit sundar sunil suraj surendra suresh surya sushant swapnil syam tanmay tariq tarun tejas
thirupathi thomas tharun tushar uday udit umesh upendra vaibhav vamsi vamshi varun vasanth vasu veeresh venkat venkatesh venkateswara
venu vignesh vihaan vijay vikas vikram vikrant vimal vinay vineet vineeth vinod vipin vipul viraj virat vishal vishnu vishwanath vivek
wasim william yadagiri yash yashwanth yogesh yuvraj zaheer zahid zakir
`);

export const FEMALE_NAMES = words(`
aarti aarthi aarohi aditi afreen aisha aishwarya akanksha akhila akshara alekhya alice alka alisha amala amanda amba ambika amisha amrita
amrutha amy anagha anandhi ananya andrea angela anika anita anitha anjali anjana anjani anju ankita annapurna anna anne anu anupama anuradha
anusha anushka anvitha aparna apoorva archana arpita aruna arundhati asha asma ayesha barbara bhagya bhagyalakshmi bhagyashree
bharathi bharati bhargavi bhavana bhavani bhavya bhumika bhuvaneswari bindu chaitra chandana chandrakala charitha charlotte chhaya chitra
daisy damini dedeepya deborah deepa deepali deepika deepthi deepti devika dhanalakshmi diana disha divya diya durga elizabeth emily emma
esha farah fatima gayatri gayathri geetha geeta geetanjali girija gowri gouri grace hannah haritha harika harini harshitha heena helen hema
hemalatha hima himabindu indira indrani indu isha ishita jahnavi janaki janani jane janvi jasmine jayanthi jayashree jayasree jayasri
jennifer jessica jhansi julia juhi jyothi jyothsna jyotsna kajal kalpana kalyani kamala kanchana kareena karen karishma kasturi katherine
kaveri kavitha kavita kavya keerthana keerthi khushboo khushi komal kousalya kriti krithika kumari kusuma lakshmi lalitha lata latha lavanya
laura laxmi leela lekha likitha lily linda lisa madhavi madhuri mahalakshmi maheshwari maheswari malathi malavika
malini mallika mamatha mamta manasa manisha manjula manjusha margaret maria mary meena meenakshi meera megha meghana menaka michelle mona
monica monika mounika mridula mrunal mythili nagalakshmi nagamani namrata namratha nandini nancy nandita navya nayana neelam neelima neeraja
neetha neetu neha nida niharika nikhila nikita nileema nimisha nirmala nisha nishitha nithya nitya nivedita nusrat olivia padma padmaja
padmavathi padmini pallavi parvathi parvati patricia pavani pavithra payal pooja poojitha poonam poornima prachi pragathi pragya prameela
pranathi pranavi prathibha prathyusha pratibha pratima preethi preeti prerna priti priya priyanka purnima pushpa rachana rachel
radha radhika ragini rajani rajeshwari rajeswari rajitha rajini rajyalakshmi rakhi ramadevi ramya rani ranjani ranjitha rashmi rashmika
rebecca reena rekha renu renuka reshma revathi revati richa riddhi ritika ritu riya roja rohini roopa rubina ruchi ruchika rukmini rupa
rupali ruth sabitha sadhana sahithi sailaja sakshi salma samantha samatha sameera samyuktha sandhya sandra sangeeta sangeetha saniya sanjana
santhoshi sapna sara sarah saraswathi saraswati sarika sarita saritha saroja savita savitha savitri shabana shailaja shaila
shalini shanthi shanti sharada sharmila sharon sheela shilpa shirisha shivani shobha shraddha shravani shravya shreya shruti shruthi shubhangi
shweta shwetha sindhu sirisha sita sitara smitha smita sneha snehalatha sobha sofia sonali sonia soumya sowjanya sowmya spandana spoorthi
sravani sravanthi sridevi srilatha srilakshmi srivalli sruthi stella subhadra suchitra sudha sudharani suguna suhasini sujatha sujata sukanya
sulochana sumalatha sumathi sunanda sunaina sunita sunitha supriya surekha susan sushma sushmita sushmitha swapna swarna swarnalatha swathi
swati swetha syeda tanuja tanvi tanya tara tejaswi tejaswini teresa trisha triveni umadevi urmila usha vaishali vaishnavi vandana vani
varalakshmi varsha varshini vasantha vasudha vasundhara veena vidya vijayalakshmi vimala vineetha yamini yashoda yasmin yogita
yogitha zainab zara zoya veni krishnaveni
`);

/** Common for women and men, or in one region for women and in another for men. */
export const UNCLEAR_NAMES = words(`
alex aman amandeep amarjeet angel arpan ashwini aswini baby balwinder bhanu bobby chaitanya chandra charanjeet chris deepu gurpreet
hardeep harjeet harpreet harsha jaspreet jaya jyoti kamal kiran kuldeep madhu mandeep mani manjeet manju manpreet naga navdeep navjot
navneet nimrat noor parminder prasanna rajinder rama ratan sai sandhu sasi sathya satinder satya shaheen shaik shaikh shashi simranjeet
sonam sonu sree sri sukhwinder suman sunny surinder swarup syed taylor teja tulasi tulsi uma veera venkata vicky vijaya vinaya
`);

/** A second or last name that itself says it: Harpreet Kaur, Kiran Kumari. */
export const FEMALE_MARKERS = words("kumari devi kaur bai begum bano khatun bibi amma");
/** The same for men, but only as a middle name: Kumar is a family name of women too. */
export const MALE_MARKERS = words("kumar");
/** Last names that are often the second half of a man's first name: Lakshmi Prasad, Durga Shankar. They make a woman's name uncertain. */
export const MALE_SECOND_PARTS = words("prasad narayana narayan shankar bhaskar prakash");
