# Same build as the authors' src/Makefile, output renamed to src_lda_noprune.
# Windows: run from an MSYS2 MinGW64 shell (mingw-w64-x86_64-gsl installed).
SRC = main.cpp lda.cpp srclda.cpp srclda_parallel.cpp eda.cpp eda_parallel.cpp \
      conceptlda.cpp conceptlda_parallel.cpp gtpoints.cpp utility.cpp

all:
	g++ -std=c++11 $(SRC) -lgsl -lm -lgslcblas -lpthread -o src_lda_noprune

clean:
	-rm -f src_lda_noprune src_lda_noprune.exe
