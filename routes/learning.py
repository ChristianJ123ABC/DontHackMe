#Dashboard, modules and tests (moved from server.py)
import secrets, MySQLdb
from flask import Blueprint, render_template, redirect, url_for, request, session, flash, abort, g
from extensions import mysql, rateLimiter
from security import login_required
from difficulty import getDifficulty
from scenarios import generateQuestions, promptExists, ScenarioError, questionCount

learningBlueprint = Blueprint("learning", __name__)


@learningBlueprint.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


#Used to tidy up the lines from the module content (what is it, how to spot, how to avoid)
#Source: https://stackoverflow.com/questions/70510297/how-to-strip-a-certain-piece-of-text-from-each-line-of-a-text-file
def splitLines(text):
    if not text:
        return []
    return [line.strip() for line in text.splitlines() if line.strip() != ""]

#MODULE LIST: Display each of the modules as cards with a brief description
@learningBlueprint.route("/modules")
@login_required
def module_list():
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM modules ORDER BY id")
    modules = cursor.fetchall()
    cursor.close()

    return render_template("module_list.html", modules=modules)


#Used to display the modules by their slug (used to help database identify sentences with spaces. e.g. social-engineering-&-phishing)
@learningBlueprint.route("/modules/<slug>")
@login_required
def module_page(slug):

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id,slug,name,description,what_it_is,how_to_spot,how_to_avoid FROM modules WHERE slug = %s", (slug,))
    module = cursor.fetchone()

    #Throws 404 not found if slug does not match
    if not module:
        cursor.close()
        abort(404)

    if not (module["what_it_is"] and module["how_to_spot"] and module["how_to_avoid"]):
        cursor.close()
        return render_template("module_page.html", module = module, available=False)

    cursor.execute("SELECT * FROM module_references WHERE module_id = %s ORDER BY id", (module["id"],))
    references = cursor.fetchall()
    cursor.close()

    return render_template("module_page.html",
                           module=module,
                           available=True,
                           whatIsIt=splitLines(module["what_it_is"]),
                           howToSpot=splitLines(module["how_to_spot"]),
                           howToAvoid=splitLines(module["how_to_avoid"]),
                           references=references)



#Used to determine difficulty of next test by user's last 3 scores in that module
def nextDifficulty(userId, moduleId):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT score FROM attempts WHERE user_id = %s AND module_id = %s ORDER BY created_at DESC, id DESC LIMIT 3", (userId, moduleId))
    rows = cursor.fetchall()
    cursor.close()

    scores = [row["score"] for row in rows]
    return getDifficulty(scores)


#START TEST: make the 5 questions, saves them and display question 1 to the user
#Process: Starts unfinished test if there is one. Otherwise, it asks OpenRouter once for questions and if it fails to takes 5 stored questions for the same module and difficulty.
#It saves the questions, the test and the 5 link rows and commits them. Fewer than 5 stored questions cause nothing to be saved

@learningBlueprint.route("/modules/<slug>/test", methods=["POST"])
@rateLimiter.limit("5 per minute; 20 per hour")
@login_required
def start_test(slug):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, slug, name, what_it_is, how_to_spot, how_to_avoid FROM modules WHERE slug = %s", (slug,))
    module = cursor.fetchone()

    if not module:
        cursor.close()
        abort(404)

    #Module requires text and prompt before a test is made
    if not (module["what_it_is"] and module["how_to_spot"] and module["how_to_avoid"]) or not promptExists(slug):
        cursor.close()
        flash("This module does not have a test yet.", "warning")
        return redirect(url_for("learning.module_page", slug=slug))

    #Delete unfinished tests that expired
    cursor.execute("DELETE FROM test_sessions WHERE user_id = %s AND module_id = %s AND status = 'in_progress' AND expires_at < NOW()", (session["user_id"], module["id"]))
    mysql.connection.commit()

    #Continue an unfinished, active test
    cursor.execute("SELECT id FROM test_sessions WHERE user_id = %s AND module_id = %s AND status = 'in_progress'", (session["user_id"], module["id"]))
    unfinished = cursor.fetchone()

    if unfinished:
        cursor.close()
        return redirect(url_for("learning.test_question", testId=unfinished["id"]))

    cursor.execute("SELECT id, source, title FROM module_references WHERE module_id = %s ORDER BY id", (module["id"],))
    references = cursor.fetchall()

    difficulty = nextDifficulty(session["user_id"], module["id"])
    cursor.close()

    try:
        questions = generateQuestions(module, references, difficulty)
    except ScenarioError: #generic error for all OpenRouter failures
        questions = None #OpenRouter failed / reply didn't pass validation

     #Generation can take 1-2 minutes and Aiven can drop an idle connection in that time (error 2013, 16 Dec).
     #If ping() fails, remove the cached connection so flask-mysqldb opens a new one: https://github.com/alexferl/flask-mysqldb
    try:
        mysql.connection.ping()
    except MySQLdb.OperationalError:
        try:
            mysql.connection.close()
        except MySQLdb.Error:
            pass
        g.pop("mysql_db", None)
    cursor = mysql.connection.cursor()

        

    questionIds = []

    if questions:
        #Saves new questions so they can be re-used if OpenRouter fails / is unavailable
        for question in questions:
            options = question["options"]
            cursor.execute(
                """
                INSERT INTO questions (
                    module_id, difficulty, scenario_type, scenario, question,
                    option_a, option_b, option_c, option_d,
                    correct_option, explanation, reference_id, model
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                """,
                (
                    module["id"],
                    difficulty,
                    question["scenario_type"],
                    question["scenario"],
                    question["question"],
                    options[0],
                    options[1],
                    options[2],
                    options[3],
                    question["correct_index"],
                    question["explanation"],
                    question["reference_id"],
                    question["model"]
                ),
            )
            questionIds.append(cursor.lastrowid)
    else:
        #Grabs the 5 stored questions for this module and difficulty
        cursor.execute("SELECT id FROM questions WHERE module_id = %s AND difficulty = %s ORDER BY RAND() LIMIT 5", (module["id"], difficulty))
        rows = cursor.fetchall()
        questionIds = [row["id"] for row in rows]

    #Not enough questions stored: nothing is saved or committed
    if len(questionIds) < questionCount:
        cursor.close()
        flash("We could not prepare the test. Please try again later.", "danger")
        return redirect(url_for("learning.module_page", slug=slug))

    testId = secrets.token_urlsafe(32) #Random test id so user cannot guess it
    cursor.execute("INSERT INTO test_sessions (id, user_id, module_id, difficulty, expires_at) VALUES (%s, %s, %s, %s, NOW() + INTERVAL 30 MINUTE)",
                   (testId, session["user_id"], module["id"], difficulty))

    #One row in link table for each question in the test
    position = 1
    for questionId in questionIds:
        cursor.execute("INSERT INTO test_questions (test_id, question_id, position) VALUES (%s, %s, %s)", (testId, questionId, position))
        position = position + 1


    #Only one commit for the new questions, the test and the link table rows being saved at once 
    mysql.connection.commit()
    cursor.close()

    return redirect(url_for("learning.test_question", testId=testId))


#QUESTION PAGE: 
#Process: finds the test that matches to the user and shows the question with the link row where the user hasn't chose an answer yet (chosen_option == NULL)

@learningBlueprint.route("/test/<testId>", methods=["GET", "POST"])
@rateLimiter.limit("30 per minute; 300 per hour", methods=["POST"])
@login_required
def test_question(testId):
    #Checks if the test id belongs to the user. if not it throws a 404 and that the id does not exist
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT t.module_id, t.difficulty, t.status, t.expires_at < NOW() AS expired, m.slug FROM test_sessions t JOIN modules m ON m.id = t.module_id WHERE t.id = %s and t.user_id = %s", (testId, session["user_id"]))
    test = cursor.fetchone()

    if not test:
        cursor.close()
        abort(404)

    if test["status"] == "completed":
        cursor.close()
        return redirect(url_for("learning.test_results", testId=testId))

    if test["expired"]:
        cursor.close()
        flash("This test has expired. Please start a new one.", "warning")
        return redirect(url_for("learning.module_page", slug=test["slug"]))

    #The current question that the user is on is the first link row that has no answer yet (chosen_option = NULL)
    cursor.execute("SELECT position, question_id FROM test_questions WHERE test_id = %s AND chosen_option IS NULL ORDER BY position LIMIT 1", (testId,))
    current = cursor.fetchone()

    if not current:
        cursor.close()
        return redirect(url_for("learning.test_results", testId=testId))


    #Submit answer
    if request.method == "POST":
        option = request.form.get("option", "")
        formPosition = request.form.get("position", "")

        if option not in ["0", "1", "2", "3"] or formPosition != str(current["position"]):
            cursor.close()
            flash("Choose one of the answers", "danger")
            return redirect(url_for("learning.test_question", testId=testId))

        cursor.execute("UPDATE test_questions SET chosen_option = %s WHERE test_id = %s AND position = %s AND chosen_option IS NULL", (int(option), testId, current["position"]))

        #rowcount is 0 if the question is already answered, only the first one counts
        #Checks if all questions have been answered
        if cursor.rowcount == 1 and current["position"] == questionCount: #5

            #Final answer: database counts the right ones, so the correct options are never sent to the page
            #JOIN: combines test_questions and questions to match the question id column with the correct answer
            cursor.execute("SELECT COUNT(*) AS total from test_questions tq JOIN questions q on q.id = tq.question_id WHERE tq.test_id = %s AND tq.chosen_option = q.correct_option", (testId,))
            correctCount = cursor.fetchone()["total"]
            score = correctCount * 100 // questionCount

            cursor.execute("UPDATE test_sessions SET status = 'completed' WHERE id = %s", (testId,))
            cursor.execute("INSERT INTO attempts (user_id, module_id, score, difficulty) VALUES (%s, %s, %s, %s)", (session["user_id"], test["module_id"], score, test["difficulty"]))

        mysql.connection.commit()
        cursor.close()
        return redirect(url_for("learning.test_question", testId=testId))

    #Next question: The correct answer and explanation are not selected here, so they cannot reach the page
    cursor.execute("SELECT scenario_type, scenario, question, option_a, option_b, option_c, option_d FROM questions WHERE id = %s", (current["question_id"],))
    question = cursor.fetchone()
    cursor.close()

    options = [question["option_a"], question["option_b"],  question["option_c"],  question["option_d"]]

    return render_template("test_question.html",
                           testId=testId,
                           slug=test["slug"],
                           number=current["position"],
                           total=questionCount,
                           difficulty=test["difficulty"],
                           scenarioType=question["scenario_type"],
                           scenario=question["scenario"],
                           question=question["question"],
                           options=options)


#RESULTS PAGE: only for finished tests that belong to the user
@learningBlueprint.route("/test/<testId>/results")
@login_required
def test_results(testId):

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT t.module_id, t.difficulty, t.status, m.slug, m.name FROM test_sessions t JOIN modules m ON m.id = t.module_id WHERE t.id = %s AND t.user_id = %s", (testId, session["user_id"]))
    test = cursor.fetchone()

    if not test:
        cursor.close()
        abort(404)

    #Unfinished text never shows correct answers
    if test["status"] != "completed":
        cursor.close()
        return redirect(url_for("learning.test_question", testId=testId))

    #Grabs the users results / answers from their completed test.
    cursor.execute("SELECT tq.position, tq.chosen_option, q.scenario, q.question, q.option_a, q.option_b, q.option_c, q.option_d, q.correct_option, q.explanation, r.source, r.title, r.url "
                   "FROM test_questions tq JOIN questions q ON q.id = tq.question_id JOIN module_references r ON r.id = q.reference_id "
                   "WHERE tq.test_id = %s ORDER BY tq.position", (testId,))

    rows = cursor.fetchall()
    cursor.close()

    if len(rows) != questionCount:
        flash("These results are no longer available", "warning")
        return redirect(url_for("learning.module_page", slug=test["slug"]))

    results = []
    correctCount = 0
    for row in rows:
        right = row["chosen_option"] == row["correct_option"]
        if right:
            correctCount = correctCount+1

        results.append({
            "right": right,
            "scenario": row["scenario"],
            "question": row["question"],
            "options": [row["option_a"], row["option_b"], row["option_c"], row["option_d"]],
            "yourAnswer": row["chosen_option"],
            "correctAnswer": row["correct_option"],
            "explanation": row["explanation"],
            "source": row["source"],
            "title": row["title"],
            "url": row["url"]
        })

    return render_template("test_results.html",
                           slug=test["slug"],
                           moduleName=test["name"],
                           difficulty=test["difficulty"],
                           nextDifficulty=nextDifficulty(session["user_id"], test["module_id"]),
                           correctCount=correctCount,
                           total=questionCount,
                           score=correctCount * 100 // questionCount,
                           results=results)

    